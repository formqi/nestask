import json,base64,hashlib,secrets,re,io,zipfile,xml.etree.ElementTree as ET
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
from urllib.parse import quote,urlsplit
LIMIT=8*1024*1024
CDN='https://novac2c.cdn.weixin.qq.com/c2c'
class Fixed(HTTPRedirectHandler):
    def redirect_request(self,*a):return None
def media(url,data=None):
    p=urlsplit(url)
    if p.scheme!='https' or not (p.hostname or '').endswith('.weixin.qq.com') or p.port not in (None,443):raise ValueError('微信文件地址不受支持')
    headers={'Content-Type':'application/octet-stream'} if data else {}
    with build_opener(ProxyHandler({}),Fixed()).open(Request(url,data,headers),timeout=40) as r:
        if data:return r.headers['x-encrypted-param']
        value=r.read(LIMIT+32)
        if len(value)>LIMIT+16:raise ValueError('微信文件超过 8 MiB')
        return value
def crypt(data,key,encrypt):
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    from cryptography.hazmat.primitives.padding import PKCS7
    if len(key)!=16:raise ValueError('微信媒体密钥无效')
    alg=Cipher(algorithms.AES(key),modes.ECB())
    if encrypt:
        pad=PKCS7(128).padder()
        ctx=alg.encryptor()
        return ctx.update(pad.update(data)+pad.finalize())+ctx.finalize()
    ctx=alg.decryptor();unpad=PKCS7(128).unpadder()
    return unpad.update(ctx.update(data)+ctx.finalize())+unpad.finalize()
def receive(item):
    x=item.get('image_item') or item.get('file_item') or item.get('voice_item') or {}
    meta=x.get('media') or {}
    url=meta.get('full_url') or CDN+'/download?encrypted_query_param='+quote(meta['encrypt_query_param'],safe='')
    key=bytes.fromhex(x['aeskey']) if x.get('aeskey') else base64.b64decode(meta['aes_key'])
    if len(key)==32:key=bytes.fromhex(key.decode())
    data=crypt(media(url),key,False)
    if item.get('voice_item'):
        import speech
        return speech.transcribe(data,x)
    return decode(x.get('file_name') or '微信图片.jpg',data)
def outgoing(wx,base,token,user,name,data):
    if not 0<len(data)<=LIMIT:raise ValueError('仅支持 1 字节至 8 MiB 的文件')
    k=secrets.token_bytes(16);fk=secrets.token_hex(16);payload=crypt(data,k,True)
    resp=wx(base,'getuploadurl',dict(filekey=fk,media_type=3,to_user_id=user,rawsize=len(data),rawfilemd5=hashlib.md5(data).hexdigest(),filesize=len(payload),no_need_thumb=True,aeskey=k.hex()),token)
    url=resp.get('upload_full_url') or CDN+'/upload?encrypted_query_param='+quote(resp['upload_param'],safe='')+'&filekey='+fk
    param=media(url,payload)
    if not param:raise ValueError('微信未返回文件地址')
    meta=dict(encrypt_query_param=param,aes_key=base64.b64encode(k.hex().encode()).decode(),encrypt_type=1)
    return dict(type=4,file_item=dict(media=meta,file_name=name,len=str(len(data))))
def decode(name,data):
    if len(data)>LIMIT or not data:raise ValueError('附件为空或超过 8 MiB')
    name=Path(name).name[:120]
    for sig,kind in ((b'\x89PNG\r\n\x1a\n','png'),(b'\xff\xd8\xff','jpeg'),(b'GIF8','gif'),(b'RIFF','webp')):
        if data.startswith(sig) and (kind!='webp' or data[8:12]==b'WEBP'):
            return dict(name=name,image=dict(type='image',source=dict(type='base64',media_type='image/'+kind,data=base64.b64encode(data).decode())))
    if data.startswith(b'%PDF'):
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(data))
        text='\n'.join(p.extract_text() or '' for p in reader.pages[:40])
    elif name.lower().endswith(('.docx','.xlsx','.pptx')):
        chunks=[]
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            parts=[p for p in z.infolist() if re.fullmatch(r'word/document.xml|xl/(?:sharedStrings|worksheets/sheet\d+).xml|ppt/slides/slide\d+.xml',p.filename)]
            if sum(p.file_size for p in parts)>16000000:raise ValueError('文档解压后过大')
            for p in parts:
                xml=z.read(p)
                if b'<!DOCTYPE' in xml:raise ValueError('不支持此文档结构')
                chunks.extend(el.text for el in ET.fromstring(xml).iter() if el.tag.split('}')[-1] in ('t','v') and el.text)
        text=' '.join(chunks)
    else:
        if b'\x00' in data:raise ValueError('不支持此文件，请上传文本、图片、PDF 或 Office 文档')
        text=data.decode('utf-8-sig')
    if not text.strip():raise ValueError('文档没有可提取的文字，请改发截图')
    return dict(name=name,text=text[:60000],truncated=len(text)>60000)
