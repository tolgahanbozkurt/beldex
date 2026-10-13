#!/usr/bin/env python3
"""Exercise the production peer-index implementation and caller's size argument."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'src/p2p/net_node.inl').read_text()
start = source.index('  template<class t_payload_net_handler>\n  size_t node_server<t_payload_net_handler>::get_random_exp_index')
end = source.index('  //-----------------------------------------------------------------------------------', start)
method = source[start:end]
caller = source[source.index('bool node_server<t_payload_net_handler>::make_new_connection_from_peerlist'):]
argument = re.search(r'random_index = get_random_exp_index\(([^;]+)\);', caller).group(1)
code = r'''
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <limits>
#include <random>
#include <set>
#include <vector>
#define MDEBUG(...) do {} while(0)
namespace crypto {
uint64_t value;
struct random_device {
 using result_type=uint64_t;
 static constexpr result_type min() {return 0;}
 static constexpr result_type max() {return UINT64_MAX;}
 result_type operator()() {return value;}
};
}
template<class T> struct node_server {
 static size_t get_random_exp_index(size_t size, double rate=0.1);
};
'''
code += method
code += 'size_t pick(size_t n) {std::vector<int> filtered(n);return node_server<void>::get_random_exp_index(' + argument + ');}\n'
code += r'''
int main() {
 size_t checks=0;
 for (size_t n=1; n<=20; ++n) {
  std::set<size_t> reached;
  for (uint64_t i=0;i<10000;++i) {
   crypto::value=static_cast<uint64_t>(static_cast<long double>(UINT64_MAX)*i/9999);
   size_t idx=pick(n); assert(idx<n); reached.insert(idx); ++checks;
  }
  assert(reached.size()==n);
 }
 crypto::value=UINT64_MAX;
 assert(node_server<void>::get_random_exp_index(0)==0);
 assert(node_server<void>::get_random_exp_index(1)==0);
 assert(node_server<void>::get_random_exp_index(2)<2);
 std::cout << checks << " peer selection bounds checks passed; every candidate reachable for sizes 1..20\n";
}
'''
with tempfile.TemporaryDirectory(prefix='beldex-peer-selection-test-') as d:
    cpp=Path(d)/'regression.cpp';binary=Path(d)/'regression'
    cpp.write_text(code)
    subprocess.run([os.environ.get('CXX','c++'),'-std=c++17','-Wall','-Wextra','-Werror',str(cpp),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
