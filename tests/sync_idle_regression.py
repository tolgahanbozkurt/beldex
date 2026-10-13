#!/usr/bin/env python3
"""Compile the changed production methods against a deterministic protocol fixture."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'src/cryptonote_protocol/cryptonote_protocol_handler.inl').read_text()

def method(name):
    start = source.index('  template<class t_core>\n', source.index('t_cryptonote_protocol_handler<t_core>::' + name) - 80)
    opening = source.index('{', source.index('::' + name, start))
    depth = 1
    end = opening + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]

callback = method('on_callback')
callback = callback[:callback.index('    if (context.m_need_flash_sync')] + '    ++normal_callbacks; return true;\n  }\n'
fixture = r'''
#include <cassert>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <mutex>
#include <optional>
#include <set>
#include <thread>
#include <vector>
#include <iostream>
#include "cryptonote_protocol/sync_idle.h"
using namespace std::chrono_literals;
#define MTRACE(...) do {} while(0)
#define MINFO(...) do {} while(0)
#define MWARNING(...) do {} while(0)
#define MCLOG(...) do {} while(0)
#define LOG_PRINT_CCONTEXT_L2(...) do {} while(0)
#define MLOG_P2P_MESSAGE(...) do {} while(0)
#define MLOG_PEER_STATE(...) do {} while(0)
#define CHECK_AND_ASSERT_MES_CC(x,...) assert(x)
namespace nodetool { using peerid_type = uint64_t; }
namespace cryptonote {
constexpr auto IDLE_PEER_KICK_TIME = 10min;
struct cryptonote_connection_context {
 enum state {state_before_handshake, state_synchronizing, state_standby, state_normal};
 state m_state = state_synchronizing;
 std::optional<std::chrono::steady_clock::time_point> m_last_request_time;
 std::set<int> m_requested_objects, m_needed_objects;
 std::atomic<uint32_t> m_callback_request_count{0}, m_sync_idle_check_requested{0};
 sync_idle_watch m_sync_idle_watch;
 uint64_t m_remote_blockchain_height = 200;
};
struct NOTIFY_REQUEST_CHAIN { struct request {std::vector<int> block_ids;}; };
struct Core {
 uint64_t height=100;
 uint64_t get_current_blockchain_height() {return height;}
 Core& get_blockchain_storage() {return *this;}
 void get_short_chain_history(std::vector<int>& ids) {ids.push_back(1);}
};
struct Queue { bool is_empty=true; bool empty() const {return is_empty;} };
struct Peers {
 cryptonote_connection_context* context;
 std::vector<cryptonote_connection_context*> callbacks;
 template<class F> void for_each_connection(F fn) {fn(*context,1);}
 void request_callback(cryptonote_connection_context& c) {callbacks.push_back(&c);}
};
template<class t_core> struct t_cryptonote_protocol_handler {
 t_core m_core; cryptonote_connection_context context; Peers peers{&context,{}};
 Peers* m_p2p=&peers; Queue m_block_queue; std::mutex m_sync_lock;
 bool m_stopping=false, m_no_sync=false; int drops=0, normal_callbacks=0, chain_requests=0, add_attempts=0;
 template<class T> void post_notify(typename T::request&, cryptonote_connection_context&) {++chain_requests;}
 void try_add_next_blocks(cryptonote_connection_context&) {++add_attempts;}
 bool kick_idle_peers(); bool on_callback(cryptonote_connection_context&);
 void check_no_request_sync_idle(cryptonote_connection_context&);
 void drop_connection(cryptonote_connection_context& c, bool fail, bool flush) {
   assert(&c==&context && !fail && !flush); ++drops;
 }
 void dispatch() {
   auto callbacks=std::move(peers.callbacks); peers.callbacks.clear();
   for(auto* c:callbacks) on_callback(*c);
 }
 void poll() {kick_idle_peers(); dispatch();}
 void age() {context.m_sync_idle_watch.since=std::chrono::steady_clock::now()-121s;
             context.m_sync_idle_watch.height=m_core.height;}
};
'''
checks = r'''
}
int main() {
 using namespace cryptonote;
 using Protocol=t_cryptonote_protocol_handler<Core>;
 int cases=0;
 auto check=[&](bool x){if(!x) std::cerr << "Failed check " << cases+1 << "\n"; assert(x); ++cases;};
 {
  Protocol p; p.poll(); check(p.drops==0 && p.context.m_sync_idle_watch.since.has_value());
  p.poll(); check(p.drops==0 && p.normal_callbacks==0 && p.chain_requests==0);
  p.age(); p.kick_idle_peers(); p.kick_idle_peers();
  check(p.peers.callbacks.size()==1); p.dispatch(); check(p.drops==1);
 }
 {
  Protocol p; p.age(); p.kick_idle_peers();
  // A response starts more work after the observation was queued.
  p.context.m_last_request_time=std::chrono::steady_clock::now(); p.dispatch();
  check(p.drops==0 && !p.context.m_sync_idle_watch.since);
 }
 {
  Protocol p; p.age(); p.kick_idle_peers(); p.context.m_requested_objects.insert(9); p.dispatch();
  check(p.drops==0 && !p.context.m_sync_idle_watch.since);
 }
 {
  Protocol p; p.age(); p.kick_idle_peers(); p.m_block_queue.is_empty=false; p.dispatch();
  check(p.drops==0 && !p.context.m_sync_idle_watch.since);
 }
 {
  Protocol p; p.age(); p.kick_idle_peers(); ++p.m_core.height; p.dispatch();
  check(p.drops==0 && p.context.m_sync_idle_watch.height==101);
 }
 {
  Protocol p; p.age(); p.kick_idle_peers(); p.context.m_state=cryptonote_connection_context::state_normal; p.dispatch();
  check(p.drops==0 && !p.context.m_sync_idle_watch.since);
 }
 {
  Protocol p; p.age(); p.context.m_remote_blockchain_height=p.m_core.height; p.poll();
  check(p.drops==0 && !p.context.m_sync_idle_watch.since);
 }
 {
  Protocol p; p.age(); p.m_no_sync=true; p.poll(); check(p.drops==0);
  p.age(); p.m_no_sync=false; p.m_stopping=true; p.poll(); check(p.drops==0);
 }
 {
  Protocol p; p.age(); std::atomic<bool> held{false},release{false};
  std::thread adding([&]{std::lock_guard lock{p.m_sync_lock};held=true;while(!release) std::this_thread::yield();});
  while(!held) std::this_thread::yield();
  const auto before=p.context.m_sync_idle_watch.since;
  // Simultaneous peer observations can lose the global lock repeatedly.
  // They must not erase an already observed period without height progress.
  for(int i=0;i<8;++i) p.poll();
  check(p.drops==0 && p.context.m_sync_idle_watch.since==before);
  release=true; adding.join(); p.poll();
  check(p.drops==1);
 }
 // Definite per-connection activity still resets the watch while another
 // peer or a block-adder holds the shared lock.
 for(int change=0;change<5;++change) {
  Protocol p; p.age(); std::atomic<bool> held{false},release{false};
  std::thread adding([&]{std::lock_guard lock{p.m_sync_lock};held=true;while(!release) std::this_thread::yield();});
  while(!held) std::this_thread::yield();
  if(change==0) p.context.m_last_request_time=std::chrono::steady_clock::now();
  if(change==1) p.context.m_requested_objects.insert(9);
  if(change==2) p.m_stopping=true;
  if(change==3) p.m_no_sync=true;
  if(change==4) p.context.m_state=cryptonote_connection_context::state_normal;
  p.check_no_request_sync_idle(p.context);
  check(p.drops==0 && !p.context.m_sync_idle_watch.since);
  release=true; adding.join();
 }
 // A skipped sample never bypasses work/state checks when the lock is available.
 for(int change=0;change<4;++change) {
  Protocol p; p.age(); std::atomic<bool> held{false},release{false};
  std::thread adding([&]{std::lock_guard lock{p.m_sync_lock};held=true;while(!release) std::this_thread::yield();});
  while(!held) std::this_thread::yield();
  p.poll(); release=true; adding.join();
  if(change==0) ++p.m_core.height;
  if(change==1) p.context.m_last_request_time=std::chrono::steady_clock::now();
  if(change==2) p.context.m_requested_objects.insert(9);
  if(change==3) p.m_block_queue.is_empty=false;
  p.poll(); check(p.drops==0);
  check(change==0 ? p.context.m_sync_idle_watch.height==101 : !p.context.m_sync_idle_watch.since);
 }
 {
  Protocol p; p.age(); p.context.m_callback_request_count=1; p.kick_idle_peers();
  check(p.peers.callbacks.empty()); p.on_callback(p.context);
  check(p.normal_callbacks==1 && p.chain_requests==1 && !p.context.m_sync_idle_watch.since);
 }
 {
  Protocol p; p.age(); p.kick_idle_peers(); ++p.context.m_callback_request_count;
  p.dispatch(); check(p.drops==0 && !p.context.m_sync_idle_watch.since);
  p.on_callback(p.context); check(p.normal_callbacks==1 && p.chain_requests==1);
 }
 {
  Protocol p; p.context.m_last_request_time=std::chrono::steady_clock::now()-11min;
  p.poll(); check(p.context.m_state==cryptonote_connection_context::state_synchronizing &&
                 p.normal_callbacks==1 && p.add_attempts==1 && p.chain_requests==0 && p.drops==0);
 }
 // A normal callback is posted after the timer claims its flag, before
 // timer delivery. Either enqueue order yields exactly one ordinary callback.
 for (bool normal_first : {false, true}) {
  Protocol p; p.age(); p.kick_idle_peers();
  ++p.context.m_callback_request_count;
  if (normal_first) p.peers.callbacks.insert(p.peers.callbacks.begin(), &p.context);
  else p.peers.callbacks.push_back(&p.context);
  p.dispatch(); check(p.drops==0 && p.normal_callbacks==1 && p.chain_requests==1 &&
                      p.context.m_callback_request_count==0 && !p.context.m_sync_idle_check_requested);
 }
 // An intervening state change never turns the observation into a chain
 // request: the remaining normal callback follows the current state once.
 for (auto state : {cryptonote_connection_context::state_normal,
                    cryptonote_connection_context::state_standby}) {
  Protocol p; p.age(); p.kick_idle_peers();
  ++p.context.m_callback_request_count; p.peers.callbacks.push_back(&p.context);
  p.context.m_state=state; p.dispatch();
  check(p.drops==0 && p.chain_requests==0 && p.normal_callbacks==1 &&
        p.add_attempts==(state==cryptonote_connection_context::state_standby ? 1 : 0));
 }
 {
  sync_idle_watch w; auto t=std::chrono::steady_clock::time_point{};
  check(!w.observe(t,100,true)); check(!w.observe(t+119s,100,true));
  check(w.observe(t+120s,100,true)); check(!w.observe(t+121s,100,false));
  check(!w.observe(t+1000s,100,true)); check(!w.observe(t+1001s,99,true));
  check(!w.observe(t,99,true));
 }
 std::cout << cases << " sync idle regression assertions passed\n";
}
'''
with tempfile.TemporaryDirectory(prefix='beldex-sync-idle-test-') as d:
    cpp = Path(d) / 'regression.cpp'
    binary = Path(d) / 'regression'
    cpp.write_text(fixture + method('kick_idle_peers') + method('check_no_request_sync_idle') + callback + checks)
    subprocess.run([os.environ.get('CXX','c++'),'-std=c++17','-pthread','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-I'+str(root/'src'),str(cpp),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
