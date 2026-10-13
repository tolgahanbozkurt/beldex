#!/usr/bin/env python3
"""Exercise the complete production block-adder with deterministic peer/core fixtures."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'src/cryptonote_protocol/cryptonote_protocol_handler.inl').read_text()
name = 'try_add_next_blocks'
start = source.index('  template<class t_core>\n', source.index('t_cryptonote_protocol_handler<t_core>::' + name) - 80)
opening = source.index('{', source.index('::' + name, start))
depth, end = 1, opening + 1
while depth:
    depth += (source[end] == '{') - (source[end] == '}')
    end += 1
method = source[start:end]

fixture = r'''
#include <cassert>
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <functional>
#include <iostream>
#include <mutex>
#include <optional>
#include <string>
#include <vector>
#include "common/beldex.h"
using namespace std::chrono_literals;
using seconds_f=std::chrono::duration<double>;
#define MINFO(...) do {} while(0)
#define MDEBUG(...) do {} while(0)
#define MERROR(...) do {} while(0)
#define MGINFO_YELLOW(...) do {} while(0)
#define MLOG_PEER_STATE(...) do {} while(0)
#define LOG_DEBUG_CC(...) do {} while(0)
#define LOG_ERROR_CCONTEXT(...) do {} while(0)
#define LOG_PRINT_CCONTEXT_L0(...) do {} while(0)
#define LOG_PRINT_CCONTEXT_L1(...) do {} while(0)
namespace crypto { using hash=int; }
namespace nodetool { using peerid_type=uint64_t; }
namespace tools { inline uint32_t get_pruning_stripe(uint64_t,uint64_t,unsigned){return 0;} }
namespace el { enum class Level {Info,Debug}; }
struct Registry {bool allowed(el::Level,const char*) {return false;}};
struct Logging { Registry registry; Registry* vRegistry(){return &registry;} } logging;
#define ELPP (&logging)
namespace cryptonote {
using connection_id_t=int;
constexpr unsigned PRUNING_LOG_STRIPES=3;
struct block {int prev_id=1;};
struct transaction {};
struct checkpoint_t {};
struct block_complete_entry {std::string block;std::vector<std::string>txs;std::string checkpoint;};
struct block_verification_context {bool m_verifivation_failed=false,m_marked_as_orphaned=false;};
struct tx_pool_options {static int from_block(){return 0;}};
struct tx_result {struct {bool m_verifivation_failed=false;}tvc;};
inline bool parse_and_validate_block_from_blob(const std::string&,block&,crypto::hash& h){h=2;return true;}
inline bool parse_and_validate_block_from_blob(const std::string&,block&){return true;}
inline bool parse_and_validate_tx_from_blob(const std::string&,transaction&){return true;}
inline bool t_serializable_object_from_blob(checkpoint_t&,const std::string&){return true;}
struct cryptonote_connection_context {
 int m_connection_id=1; bool m_is_income=false,closed=false;
 std::vector<int>m_needed_objects; uint64_t m_last_response_height=1000;
};
struct Span {uint64_t height;std::vector<block_complete_entry> blocks;int owner;};
struct Queue {
 std::vector<Span> spans;std::vector<int> removed;
 bool get_next_span(uint64_t& h,std::vector<block_complete_entry>& b,int& id) {
  if(spans.empty())return false;
  auto& s=spans.front();h=s.height;b=s.blocks;id=s.owner;return true;
 }
 void remove_spans(int owner,uint64_t height) {
  removed.push_back(owner);
  spans.erase(std::remove_if(spans.begin(),spans.end(),[&](const Span&s){return s.owner==owner && s.height==height;}),spans.end());
 }
 bool requested(int){return false;}
 uint64_t get_data_size(){return 0;} size_t get_num_filled_spans(){return spans.size();}
 std::string get_overview(uint64_t){return "[]";}
};
struct Core {
 uint64_t height=100;bool prepared=false,mining_paused=false,inject_done=false,stop_on_bad=false;
 int prepares=0,cleanups=0,accepted=0,rejected=0;bool* stopping=nullptr;
 std::function<void()> inject;
 uint64_t get_current_blockchain_height(){return height;}
 uint64_t get_target_blockchain_height(){return 1000;}
 void pause_mine(){mining_paused=true;}void resume_mine(){mining_paused=false;}
 bool have_block(int hash){return hash==1;}
 bool prepare_handle_incoming_blocks(const std::vector<block_complete_entry>& blocks,std::vector<block>& parsed) {
  assert(!prepared);prepared=true;++prepares;parsed.resize(blocks.size());return true;
 }
 bool cleanup_handle_incoming_blocks(){assert(prepared);prepared=false;++cleanups;return true;}
 std::vector<tx_result> handle_incoming_txs(const std::vector<std::string>& txs,int) {
  std::vector<tx_result> result;for(const auto& tx:txs){tx_result r;r.tvc.m_verifivation_failed=tx=="bad";result.push_back(r);}return result;
 }
 void handle_incoming_block(const std::string& blob,const block*,block_verification_context& result,checkpoint_t*,bool) {
  assert(prepared);
  if(blob=="bad" || blob=="orphan") {++rejected;result.m_verifivation_failed=blob=="bad";result.m_marked_as_orphaned=blob=="orphan";if(stop_on_bad)*stopping=true;return;}
  ++height;++accepted;if(!inject_done&&inject){inject_done=true;inject();}
 }
};
struct Timer {bool active=false;void resume(){active=true;}void pause(){active=false;}};
struct TrackedMutex {
 std::mutex mutex;bool locked=false;
 bool try_lock(){if(!mutex.try_lock())return false;locked=true;return true;}
 void unlock(){locked=false;mutex.unlock();}
};
struct Peers {
 cryptonote_connection_context* foreign=nullptr;std::vector<int>lookups;
 template<class F> bool for_connection(int id,F fn){lookups.push_back(id);if(foreign && foreign->m_connection_id==id&&!foreign->closed){fn(*foreign,1);return true;}return false;}
 void add_used_stripe_peer(cryptonote_connection_context&){}
};
template<class t_core> struct t_cryptonote_protocol_handler {
 t_core m_core;Queue m_block_queue;TrackedMutex m_sync_lock;Timer m_add_timer;Peers peers;Peers* m_p2p=&peers;
 bool m_stopping=false;uint64_t m_sync_old_spans_downloaded=0,m_sync_start_height=100;
 std::optional<std::chrono::steady_clock::time_point>m_last_add_end_time;
 int requests=0;bool request_success=true;std::vector<int> dropped;
 cryptonote_connection_context caller,foreign;
 t_cryptonote_protocol_handler(){foreign.m_connection_id=2;peers.foreign=&foreign;m_core.stopping=&m_stopping;}
 int try_add_next_blocks(cryptonote_connection_context&);
 bool should_download_next_span(cryptonote_connection_context&,bool){return false;}
 bool should_drop_connection(cryptonote_connection_context&,unsigned){return false;}
 std::pair<unsigned,unsigned>get_next_needed_pruning_stripe(){return{0,0};}
 std::string get_periodic_sync_estimate(uint64_t,uint64_t){return "";}
 void notify_new_stripe(cryptonote_connection_context&,unsigned){}
 void drop_connection(cryptonote_connection_context& c,bool,bool){dropped.push_back(c.m_connection_id);c.closed=true;}
 bool request_missing_objects(cryptonote_connection_context& c,bool check,bool force) {
  assert(c.m_connection_id==caller.m_connection_id&&!c.closed && check && !force);
  assert(!m_core.prepared&&!m_core.mining_paused&&!m_add_timer.active);
  assert(m_block_queue.spans.empty());
  assert(!m_sync_lock.locked);assert(m_sync_lock.try_lock());m_sync_lock.unlock();++requests;return request_success;
 }
 void scenario(const std::string& failure,bool owner_gone,bool own_bad=false) {
  Span bad{50,{{failure,{failure=="tx" ? "bad" : "good"},""}},own_bad?1:2};
  if(own_bad){m_block_queue.spans={bad};peers.foreign=&caller;return;}
  Span good{100,std::vector<block_complete_entry>(20,{"good",{"good"},""}),1};
  m_block_queue.spans={good};foreign.closed=owner_gone;
  m_core.inject=[this,bad]{m_block_queue.spans.push_back(bad);};
 }
};
'''
checks = r'''
}
int main(){
 using P=cryptonote::t_cryptonote_protocol_handler<cryptonote::Core>;
 int checks=0;auto check=[&](bool v){if(!v)std::cerr<<"Failed check "<<checks+1<<"\n";assert(v);++checks;};
 for(const std::string failure:{"bad","orphan","tx"})for(bool gone:{false,true}){
  P p;p.scenario(failure,gone);p.try_add_next_blocks(p.caller);
  check(p.m_core.height==120&&p.m_core.accepted==20);
  check(p.m_core.prepares==2&&p.m_core.cleanups==2);
  check(p.m_block_queue.spans.empty()&&p.requests==1);
  check(!p.caller.closed&&p.foreign.closed);
  check(p.dropped==std::vector<int>(gone?std::vector<int>{}:std::vector<int>{2}));
  check(p.peers.lookups==std::vector<int>{2});
 }
 for(const std::string failure:{"bad","orphan","tx"}){
  P p;p.scenario(failure,false,true);p.try_add_next_blocks(p.caller);
  check(p.requests==0&&p.caller.closed&&p.dropped==std::vector<int>{1});
  check(p.m_core.height==100&&p.m_core.accepted==0&&p.m_core.cleanups==1);
  check(p.m_block_queue.spans.empty()&&!p.m_core.prepared&&!p.m_core.mining_paused);
 }
 {
  P p;p.scenario("bad",true);p.m_core.stop_on_bad=true;p.try_add_next_blocks(p.caller);
  check(p.requests==0&&p.m_core.cleanups==2&&p.m_block_queue.spans.empty());
 }
 {
  P p;p.scenario("bad",true);p.request_success=false;p.try_add_next_blocks(p.caller);
  check(p.requests==1&&p.dropped==std::vector<int>{1});
 }
 std::cout<<checks<<" foreign-span continuation assertions passed\n";
}
'''
with tempfile.TemporaryDirectory(prefix='beldex-foreign-span-test-') as directory:
    cpp = Path(directory) / 'regression.cpp'
    binary = Path(directory) / 'regression'
    cpp.write_text(fixture + method + checks)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-pthread', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-Wno-unused-variable', '-Wno-unused-but-set-variable',
                    '-I' + str(root / 'src'), str(cpp), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
