#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the exact revised count-return function as a host-only unit.
This is not a GPT/UFS or hardware execution test."""
import pathlib,re,subprocess,tempfile,sys
p=pathlib.Path(sys.argv[1])
s=p.read_text()
start=s.index('if (lu == 0 && count - base == 65)')
end=s.index('return count - base == layout[lu].used ? 0 : -EINVAL;',start)+len('return count - base == layout[lu].used ? 0 : -EINVAL;')
body=s[start:end]
layout=[int(x) for x in re.findall(r'\{\s*\d+,\s*\d+,\s*\d+,\s*(\d+)\s*\}',s)[:6]]
assert layout==[66,10,10,3,98,6]
src='#include <errno.h>\n#include <stdio.h>\n#include <stdlib.h>\nstatic struct {unsigned used;} layout[]='+str(layout).replace('[','{{').replace(']','}}').replace(',','},{')+';\nstatic int check(unsigned lu,unsigned count,unsigned base){'+body+'}\nint main(int argc,char**argv){if(argc!=3)return 2;printf("%d\\n",check(atoi(argv[1]),atoi(argv[2]),0));}\n'
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d); (p/'test.c').write_text(src)
 subprocess.run(['gcc','-Wall','-Wextra','-O2',str(p/'test.c'),'-o',str(p/'test')],check=True)
 tests=[(0,65,0),(0,66,0),(0,64,-22),(0,67,-22)]
 for lu,v in enumerate(layout[1:],1):tests.extend([(lu,v,0),(lu,v-1,-22),(lu,v+1,-22)])
 for lu,used,expected in tests:
  got=int(subprocess.check_output([str(p/'test'),str(lu),str(used)]))
  assert got==expected,(lu,used,got)
 print(f'{len(tests)} exact count-branch checks passed; 65/66 LU0 only; no other counts accepted')
