"""Count process starts per root program, by polling the pid list every few ms (macOS, no root)."""
import ctypes,struct,time,collections,re,sys,json
lib=ctypes.CDLL("/usr/lib/libSystem.dylib",use_errno=True)
N=20000; buf=(ctypes.c_int*N)(); info=ctypes.create_string_buffer(136)
def pids():
    n=lib.proc_listallpids(buf,ctypes.sizeof(buf)); return set(buf[:n])
def bsd(p):
    if lib.proc_pidinfo(p,3,ctypes.c_uint64(0),info,136)!=136: return None
    r=info.raw; return struct.unpack_from("I",r,16)[0], r[48:64].split(b"\0")[0].decode(errors="replace")
ab=ctypes.create_string_buffer(262144)
def args(p):
    mib=(ctypes.c_int*3)(1,49,p); sz=ctypes.c_size_t(262144)
    if lib.sysctl(mib,3,ab,ctypes.byref(sz),None,0)!=0 or sz.value<8: return None
    r=ab.raw[:sz.value]; argc=struct.unpack_from("i",r)[0]; rest=r[4:].split(b"\0",1)
    if len(rest)<2: return None
    a=rest[1].lstrip(b"\0").split(b"\0")[:argc]; return " ".join(x.decode(errors="replace") for x in a)
T=float(sys.argv[1]) if len(sys.argv)>1 else 40
seen={}
for p in pids(): 
    b=bsd(p)
    seen[p]=[b[0],b[1],args(p),0] if b else [0,"?",None,0]
prev=set(seen); t0=time.time(); loops=0; new=0; missed=0
while time.time()-t0<T:
    cur=pids(); loops+=1
    for p in cur-prev:
        new+=1; b=bsd(p)
        if b is None: missed+=1; seen[p]=[0,"gone",None,1]; continue
        seen[p]=[b[0],b[1],args(p),1]
    # an exec changes the arguments: read the youngest again
    prev=cur; time.sleep(0.003)
dt=time.time()-t0
def key(s,w=70):
    s=re.sub(r"\S*/(?=[^/\s]+)","",s or ""); return s[:w]
def chain(p):
    c=[]
    while p in seen and p>1 and len(c)<30: c.append(p); p=seen[p][0]
    return c
owner=collections.Counter(); leaf=collections.Counter(); src=collections.Counter(); ex={}
script=re.compile(r"[\w.@-]+\.(?:sh|py|mjs|js|ts)\b|pre-commit|pre-push|commit-msg")
for p,v in seen.items():
    if not v[3]: continue
    c=chain(p); leaf[v[1]]+=1
    top=next((x for x in c[1:] if (seen[x][1] in("claude",) or re.match(r"(\S*/)?claude( |$)",seen[x][2] or "")) and not seen[x][3]),None)
    owner[top]+=1
    # outermost script below the owner
    s=None
    for x in c[1:] if len(c)>1 else c:
        if x==top: break
        m=script.search(seen[x][2] or "")
        if m: s=m.group(0)
    src[(s or ("(direct) "+key(seen[c[1]][2] or seen[c[1]][1],40) if len(c)>1 else "(orphan) "+v[1]))]+=1
print(json.dumps({"seconds":round(dt),"polls":loops,"starts":new,"per_s":round(new/dt),"unread":missed}))
import subprocess
def cwd(p):
    o=subprocess.run(["/usr/sbin/lsof","-a","-p",str(p),"-d","cwd","-Fn"],capture_output=True,text=True).stdout
    return next((l[1:] for l in o.splitlines() if l.startswith("n")),"?")
print("== by claude session"); 
for k,x in owner.most_common(14): print(x,k,cwd(k)[-60:] if k else "no claude above")
print("== by outermost script"); 
for k,x in src.most_common(45): print(x,k)
print("== by program")
for k,x in leaf.most_common(20): print(x,k)
