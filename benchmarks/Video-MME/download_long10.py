import threading,concurrent.futures,io,json,random,requests,shutil,struct,time,zipfile,zlib,subprocess,traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parent
BASE='https://hf-mirror.com/datasets/lmms-eval/Video-MME/resolve/main/'
START=time.time()
URLS={}
URL_LOCK=threading.Lock()
def save(name,data):
 p=ROOT/name;t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(data,ensure_ascii=False,indent=2));t.replace(p)
def fetch_range(name,start,end):
 for attempt in range(7):
  try:
   with URL_LOCK:
    if name not in URLS:
     probe=requests.get(BASE+name+'?download=true',timeout=(10,20),stream=True)
     probe.raise_for_status();URLS[name]=probe.url;probe.close()
    u=URLS[name]
   begun=time.monotonic()
   with requests.get(u,headers={'Range':f'bytes={start}-{end}'},timeout=(10,20),stream=True) as x:
    x.raise_for_status()
    if x.status_code!=206 or not x.headers.get('Content-Range','').startswith(f'bytes {start}-{end}/'):
     raise ValueError('Server did not honor byte range')
    chunks=[];received=0
    for block in x.iter_content(65536):
     chunks.append(block);received+=len(block)
     if received>end-start+1:raise ValueError('Oversized range')
     if time.monotonic()-begun>90:raise TimeoutError('Range exceeded total time budget')
    if received!=end-start+1:raise ValueError('Incomplete range')
    return b''.join(chunks)
  except Exception as exc:
   if attempt==6:raise RuntimeError('Range download failed for '+name+' at '+str(start)) from None
   print('RETRY',name,start,type(exc).__name__,flush=True);time.sleep(min(2**attempt,20))
class Tail(io.RawIOBase):
 def __init__(self,tail,size):self.tail,self.size,self.pos=tail,size,0
 def seekable(self):return True
 def tell(self):return self.pos
 def seek(self,off,whence=0):self.pos=off if whence==0 else self.pos+off if whence==1 else self.size+off;return self.pos
 def read(self,n=-1):
  origin=self.size-len(self.tail)
  if self.pos<origin:raise ValueError('Central directory exceeds tail')
  end=self.size if n<0 else min(self.size,self.pos+n);b=self.tail[self.pos-origin:end-origin];self.pos=end;return b
def index_zip(entry):
 name,size=entry['path'],entry['size'];p=ROOT/'archive_indexes'/name.replace('.zip','.json');p.parent.mkdir(exist_ok=True)
 if p.exists():return json.loads(p.read_text())
 tail=fetch_range(name,max(0,size-262144),size-1)
 z=zipfile.ZipFile(Tail(tail,size));records=[{'archive':name,'filename':x.filename,'size':x.file_size,'compressed_size':x.compress_size,'offset':x.header_offset,'crc':x.CRC,'method':x.compress_type} for x in z.infolist() if not x.is_dir()]
 p.write_text(json.dumps(records,indent=2));print('INDEX',name,len(records),flush=True);return records
def download(record):
 vid=record['videoID'];dest=ROOT/'videos'/(vid+'.mp4');dest.parent.mkdir(exist_ok=True)
 stamp=dest.with_suffix('.verified.json')
 if dest.exists() and stamp.exists():return json.loads(stamp.read_text())
 item=record['member'];size=item['compressed_size'];part=dest.with_suffix('.compressed.part')
 if shutil.disk_usage(ROOT).free<item['size']+size+2*1024**3:raise RuntimeError('Insufficient free disk space; keeping 2 GiB reserve')
 header=fetch_range(item['archive'],item['offset'],item['offset']+29)
 fields=struct.unpack('<4s5H3I2H',header)
 if fields[0]!=b'PK\x03\x04' or fields[2]&1 or fields[3]!=item['method']:raise ValueError('Unsupported local ZIP header')
 data_start=item['offset']+30+fields[-2]+fields[-1]
 offset=part.stat().st_size if part.exists() else 0
 if offset>size:raise ValueError('Partial file larger than archive member')
 begun=time.time();initial=offset
 with part.open('ab') as f:
  while offset<size:
   end=min(size,offset+8*1024**2)
   block=fetch_range(item['archive'],data_start+offset,data_start+end-1);f.write(block);f.flush();offset=end
   print('PROGRESS',vid,f'{offset/size:.1%}',f'{(offset-initial)/max(time.time()-begun,.001)/1e6:.2f} MB/s',flush=True)
 tmp=dest.with_suffix('.mp4.part');decompressor=zlib.decompressobj(-15) if item['method']==8 else None
 if item['method'] not in (0,8):raise ValueError('Unsupported ZIP compression')
 crc=0;written=0
 with part.open('rb') as inp,tmp.open('wb') as out:
  while True:
   b=inp.read(1024**2)
   if not b:break
   b=decompressor.decompress(b) if decompressor else b;out.write(b);written+=len(b);crc=zlib.crc32(b,crc)
  if decompressor:
   b=decompressor.flush();out.write(b);written+=len(b);crc=zlib.crc32(b,crc)
 if written!=item['size'] or crc!=item['crc'] or (decompressor and not decompressor.eof):raise ValueError('ZIP member integrity check failed')
 probe=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,width,height','-of','json',str(tmp)],capture_output=True,text=True,check=True)
 metadata=json.loads(probe.stdout);duration=float(metadata['format']['duration'])
 tmp.replace(dest);part.unlink()
 result={'videoID':vid,'video_path':str(dest),'bytes':written,'crc32_verified':True,'duration_seconds':duration,'probe':metadata,'seconds':time.time()-begun}
 stamp.write_text(json.dumps(result,indent=2));print('DONE',vid,round(duration,2),'seconds',written,'bytes',flush=True);return result
def main():
 save('download_status.json',{'state':'indexing','started':START})
 rows=json.loads((ROOT/'annotations.json').read_text());entries=json.loads((ROOT/'repository_files.json').read_text());archives=[x for x in entries if x['path'].startswith('videos_chunked_')]
 members=[]
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  for records in pool.map(index_zip,archives):members.extend(records)
 mapping={Path(x['filename']).stem:x for x in members};unique={x['videoID']:x for x in rows if x['duration']=='long' and x['videoID'] in mapping}
 rng=random.Random(20261201);selected=rng.sample(sorted(unique),10)
 manifest=[{'videoID':vid,'video_id':unique[vid]['video_id'],'domain':unique[vid]['domain'],'duration':'long','member':mapping[vid]} for vid in selected]
 save('long10_manifest.json',{'seed':20261201,'selection':'uniform sample without replacement from available long videos; no answer-based selection','total_download_bytes':sum(x['member']['compressed_size'] for x in manifest),'total_video_bytes':sum(x['member']['size'] for x in manifest),'videos':manifest})
 subset=[x for x in rows if x['videoID'] in selected];save('long10_annotations.json',subset)
 save('long10_questions.json',[{k:v for k,v in x.items() if k!='answer'} for x in subset]);save('long10_answers.json',[{'question_id':x['question_id'],'answer':x['answer']} for x in subset])
 print('SELECTED',len(manifest),'videos',len(subset),'questions','GB',sum(x['member']['compressed_size'] for x in manifest)/1e9,flush=True)
 completed=[]
 save('download_status.json',{'state':'downloading','completed':0,'total':10,'started':START})
 with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
  futures={pool.submit(download,x):x['videoID'] for x in manifest}
  for fut in concurrent.futures.as_completed(futures):
   completed.append(fut.result());save('download_status.json',{'state':'downloading','completed':len(completed),'total':10,'started':START,'elapsed_seconds':time.time()-START,'videos':completed})
 save('download_status.json',{'state':'complete','completed':10,'total':10,'question_count':len(subset),'started':START,'elapsed_seconds':time.time()-START,'videos':completed})
 print('COMPLETE',round(time.time()-START,2),'seconds',flush=True)
if __name__=='__main__':
 try:main()
 except Exception as exc:
  save('download_status.json',{'state':'failed','error':str(exc),'elapsed_seconds':time.time()-START});traceback.print_exc();raise
