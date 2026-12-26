"""Short, offline Mandarin recognition in a disposable worker."""
import sys,io,os,subprocess,json,ctypes as C
from pathlib import Path
def transcribe(data,item):
    proc=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),str(int(item.get('encode_type') or 0)),str(int(item.get('sample_rate') or 16000))],
        input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=50,cwd='/',env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','OPENBLAS_NUM_THREADS':'1','MALLOC_ARENA_MAX':'2'})
    if proc.returncode or not proc.stdout.strip():raise ValueError('没听清这条语音，请重发清晰的普通话或文字。')
    return proc.stdout.decode().strip()
def decode(data,fmt,rate):
    if data[:12].find(b'#!SILK')>=0 or fmt==6:
        import pysilk
        out=io.BytesIO()
        pysilk.decode(io.BytesIO(data),out,16000)
        return out.getvalue()
    flags=['-f','s16le','-ar',str(rate),'-ac','1'] if fmt==1 and 8000<=rate<=48000 else []
    return subprocess.run(['/usr/bin/ffmpeg','-v','error','-protocol_whitelist','pipe',*flags,'-i','pipe:0','-t','91','-f','s16le','-ac','1','-ar','16000','pipe:1'],input=data,stdout=subprocess.PIPE,timeout=12,check=True).stdout
def recognize(pcm):
    if not 6400<=len(pcm)<=90*32000:return ''
    base=Path(__file__).resolve().parent
    lib=C.CDLL(str(base/'libvosk.so'))
    P,S,I=C.c_void_p,C.c_char_p,C.c_int
    def fn(name,ret,*args):
        f=getattr(lib,'vosk_'+name);f.argtypes=args;f.restype=ret;return f
    fn('set_log_level',None,I)(-1)
    model=fn('model_new',P,S)(os.fsencode(base/'vosk-model-small-cn-0.22'))
    if not model:raise ValueError()
    rec=fn('recognizer_new',P,P,C.c_float)(model,16000)
    if not rec:raise ValueError()
    fn('recognizer_set_words',None,P,I)(rec,1)
    accept=fn('recognizer_accept_waveform',I,P,S,I)
    words=[]
    for i in range(0,len(pcm),8000):
        chunk=pcm[i:i+8000]
        code=accept(rec,chunk,len(chunk))
        if code<0:raise ValueError()
        if code:words.extend(json.loads(fn('recognizer_result',S,P)(rec)).get('result',[]))
    words.extend(json.loads(fn('recognizer_final_result',S,P)(rec)).get('result',[]))
    if not words or min(w['conf'] for w in words)<.48 or sum(w['conf'] for w in words)/len(words)<.80:return ''
    return ''.join(w['word'] for w in words)
if __name__=='__main__':
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(4096*1024**2,)*2)
    resource.setrlimit(resource.RLIMIT_CPU,(35,35))
    print(recognize(decode(sys.stdin.buffer.read(),*map(int,sys.argv[1:]))))
