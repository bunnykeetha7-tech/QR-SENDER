from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from collections import defaultdict, deque
from pathlib import Path
import hashlib, secrets, re, time, threading, tempfile, hmac
import logging
from urllib.parse import quote, urlsplit

import jwt
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .database import Base, engine, get_db, SessionLocal
from . import storage
from .models import Business, FileRecord, QRCode, Receiver, RevokedToken, Upload, User, now
from .security.uploads import ALLOWED_EXTENSIONS, validate_payload

hashing = PasswordHasher()
logger = logging.getLogger("qr_sender")
DUMMY_PASSWORD_HASH=hashing.hash("dummy-password-used-for-unknown-accounts")
ALLOWED = ALLOWED_EXTENSIONS
def token_for(user):
    jti=secrets.token_urlsafe(24)
    return jwt.encode({"sub":str(user.id),"jti":jti,"iat":datetime.now(timezone.utc),"exp":datetime.now(timezone.utc)+timedelta(hours=2)},settings.jwt_secret,algorithm="HS256")
def owner_id(authorization: str | None, db: Session):
    if not authorization or not authorization.startswith("Bearer "): raise HTTPException(401,"Sign in required")
    try:
        claims=jwt.decode(authorization[7:],settings.jwt_secret,algorithms=["HS256"])
        uid=int(claims["sub"]); jti=claims["jti"]
    except Exception: raise HTTPException(401,"Invalid or expired token")
    if db.get(RevokedToken,jti): raise HTTPException(401,"Session has been revoked")
    if not db.get(User,uid): raise HTTPException(401,"Invalid account")
    return uid
def business_for(uid, db):
    b=db.scalar(select(Business).where(Business.owner_id==uid))
    if not b: raise HTTPException(404,"Register a business first")
    return b
def safe_name(name):
    clean=(name or "upload").replace("\\","/").split("/")[-1]
    clean="".join(ch for ch in clean if ch.isprintable() and ch not in "\x00")
    return clean[:180] or "upload"

@asynccontextmanager
async def lifespan(app):
    if settings.environment.lower() != "production":
        Base.metadata.create_all(engine)
    if settings.storage_provider.lower() == "local": Path(settings.storage_dir).mkdir(parents=True,exist_ok=True)
    cleanup_expired_uploads()
    yield

def cleanup_expired_uploads():
    """Delete expired uploads and their stored objects; retry failed deletions next start."""
    cutoff=now()-timedelta(days=settings.retention_days)
    db=SessionLocal()
    try:
        expired=db.scalars(select(Upload).where(Upload.created_at<cutoff)).all()
        removed=0
        for upload in expired:
            try:
                for record in upload.files:
                    storage.delete(record.storage_path)
                db.delete(upload);removed+=1
            except Exception:
                logger.warning("Retention cleanup could not remove upload record %s; will retry",upload.id)
        db.commit()
        if removed: logger.info("Retention cleanup removed %s expired uploads",removed)
    except Exception:
        db.rollback()
        logger.exception("Retention cleanup failed; it will retry on the next API start")
    finally:
        db.close()

app=FastAPI(title="QR Sender API",version="0.1.0",lifespan=lifespan,docs_url=None if settings.environment.lower()=="production" else "/docs",redoc_url=None if settings.environment.lower()=="production" else "/redoc")
app.add_middleware(CORSMiddleware,allow_origins=settings.cors_origins,allow_methods=["GET","POST","PUT","DELETE","OPTIONS"],allow_headers=["Authorization","Content-Type","X-Upload-Token"],allow_credentials=False)
_rate_lock=threading.Lock(); _rate_events=defaultdict(deque)
_RATE_POLICIES=(("/api/auth/login",12,60),("/api/auth/register",5,3600),("/api/auth/change-password",5,3600),("/api/public/upload/",50,60),("/api/public/upload/",250,3600))

@app.middleware("http")
async def security_middleware(request:Request,call_next):
    if len(request.headers)>80 or sum(len(k)+len(v) for k,v in request.headers.items())>32768:
        return JSONResponse({"detail":"Request headers are too large"},status_code=431)
    if len(request.url.query)>2048 or len(request.query_params)>100:
        return JSONResponse({"detail":"Too many or oversized query parameters"},status_code=414)
    try:declared=int(request.headers.get("content-length","0"))
    except ValueError:declared=0
    if request.url.path.startswith("/api/public/upload/") and request.url.path.endswith("/file"):
        if declared>settings.max_file_mb*1024*1024+2*1024*1024:return JSONResponse({"detail":"Upload request is too large"},status_code=413)
    elif declared>2*1024*1024:return JSONResponse({"detail":"Request body is too large"},status_code=413)
    policies=[p for p in _RATE_POLICIES if (request.url.path==p[0] or (p[0].endswith("/") and request.url.path.startswith(p[0]))) and request.method in {"POST","PUT"}]
    if policies:
        current=time.monotonic(); client=request.client.host if request.client else "unknown"
        with _rate_lock:
            for policy in policies:
                key=(client,policy[0],policy[1]);events=_rate_events[key]
                while events and current-events[0]>policy[2]: events.popleft()
                if len(events)>=policy[1]:
                    return JSONResponse({"detail":"Too many requests. Try again later."},status_code=429,headers={"Retry-After":str(max(1,int(policy[2]-(current-events[0])))),"X-Content-Type-Options":"nosniff"})
                events.append(current)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"]="sandbox; default-src 'none'" if request.url.path.endswith("/preview") else "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    response.headers["Cache-Control"]="no-store"
    return response

@app.get("/api/health")
def health(): return {"status":"ok"}

@app.post("/api/auth/register")
def register(data:dict,db:Session=Depends(get_db)):
    email=str(data.get("email","")).strip().lower(); password=str(data.get("password","")); name=str(data.get("name","")).strip()
    if not email or len(email)>320 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) or len(password)<10 or len(password)>1024 or not name or len(name)>120: raise HTTPException(400,"Valid name, email and password (10 to 1024 characters) are required")
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,"Email is already registered")
    u=User(name=name,email=email,password_hash=hashing.hash(password)); db.add(u); db.commit(); db.refresh(u)
    return {"access_token":token_for(u),"token_type":"bearer","user":{"id":u.id,"name":u.name,"email":u.email}}

@app.post("/api/auth/login")
def login(data:dict,db:Session=Depends(get_db)):
    u=db.scalar(select(User).where(User.email==str(data.get("email","")).lower()))
    password=str(data.get("password",""))
    try: valid=bool(len(password)<=1024 and hashing.verify(u.password_hash if u else DUMMY_PASSWORD_HASH,password))
    except (VerifyMismatchError,VerificationError): valid=False
    if not valid: raise HTTPException(401,"Incorrect email or password")
    return {"access_token":token_for(u),"token_type":"bearer","user":{"id":u.id,"name":u.name,"email":u.email}}

@app.get("/api/auth/me")
def me(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    u=db.get(User,owner_id(authorization,db)); return {"id":u.id,"name":u.name,"email":u.email}

@app.post("/api/auth/logout")
def logout(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    owner_id(authorization,db); claims=jwt.decode(authorization[7:],settings.jwt_secret,algorithms=["HS256"])
    db.query(RevokedToken).filter(RevokedToken.expires_at<datetime.now(timezone.utc)).delete(synchronize_session=False)
    db.merge(RevokedToken(jti=claims["jti"],expires_at=datetime.fromtimestamp(claims["exp"],timezone.utc)));db.commit()
    return {"logged_out":True}

@app.post("/api/auth/change-password")
def change_password(data:dict,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    uid=owner_id(authorization,db); user=db.get(User,uid)
    current=str(data.get("current_password","")); new=str(data.get("new_password",""))
    if len(new)<10 or len(new)>1024: raise HTTPException(400,"New password must be between 10 and 1024 characters")
    try: valid=bool(len(current)<=1024 and hashing.verify(user.password_hash,current))
    except (VerifyMismatchError,VerificationError): valid=False
    if not valid: raise HTTPException(400,"Current password is incorrect")
    try: same_password=hashing.verify(user.password_hash,new)
    except VerifyMismatchError: same_password=False
    if same_password: raise HTTPException(400,"Choose a different password")
    user.password_hash=hashing.hash(new); db.commit()
    return {"password_changed":True}

@app.post("/api/business")
def create_business(data:dict,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    uid=owner_id(authorization,db); name=str(data.get("business_name","")).strip()
    if not name or len(name)>180: raise HTTPException(400,"Business name is required and must be 180 characters or fewer")
    for key,limit in (("address",500),("phone",40),("logo",500)):
        value=data.get(key)
        if value is not None and (not isinstance(value,str) or len(value)>limit):raise HTTPException(400,f"{key} is invalid or too long")
    logo=data.get("logo")
    if logo and urlsplit(logo).scheme not in {"http","https"}:raise HTTPException(400,"Logo must use HTTP or HTTPS")
    if db.scalar(select(Business).where(Business.owner_id==uid)): raise HTTPException(409,"An account can register one business")
    base=re.sub(r"[^a-z0-9]+","-",name.lower()).strip("-")[:70] or "shop"; slug=base
    while db.scalar(select(Business).where(Business.business_slug==slug)): slug=f"{base}-{secrets.token_hex(3)}"
    b=Business(owner_id=uid,business_name=name,business_slug=slug,address=data.get("address"),phone=data.get("phone"),logo=data.get("logo")); db.add(b); db.commit(); db.refresh(b)
    q=QRCode(business_id=b.id,token=secrets.token_urlsafe(18),public_url=f"{settings.public_base_url.rstrip('/')}/upload/{slug}"); db.add(q); db.commit()
    return business_dict(b)

def business_dict(b): return {"id":b.id,"business_name":b.business_name,"business_slug":b.business_slug,"address":b.address,"phone":b.phone,"logo":b.logo,"public_url":b.qr.public_url if b.qr else None,"max_file_mb":b.max_file_mb,"max_files":b.max_files,"allowed_extensions":sorted(set(b.allowed_extensions.split(",")) & ALLOWED)}

@app.get("/api/business/me")
def business_me(authorization:str|None=Header(default=None),db:Session=Depends(get_db)): return business_dict(business_for(owner_id(authorization,db),db))

@app.put("/api/business/settings")
def settings_update(data:dict,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db)
    limits={"business_name":180,"address":500,"phone":40,"logo":500}
    for key,limit in limits.items():
        if key in data:
            value=data[key]
            if value is not None and (not isinstance(value,str) or len(value)>limit):raise HTTPException(400,f"{key} is invalid or too long")
            if key=="business_name" and not value:raise HTTPException(400,"Business name cannot be empty")
            if key=="logo" and value and urlsplit(value).scheme not in {"http","https"}:raise HTTPException(400,"Logo must use HTTP or HTTPS")
            setattr(b,key,value)
    if "max_file_mb" in data:
        try: value=int(data["max_file_mb"])
        except (TypeError,ValueError): raise HTTPException(400,"Maximum file size must be a whole number")
        if not 1<=value<=50: raise HTTPException(400,"Maximum file size must be between 1 and 50 MB")
        b.max_file_mb=value
    if "max_files" in data:
        try: value=int(data["max_files"])
        except (TypeError,ValueError): raise HTTPException(400,"Maximum file count must be a whole number")
        if not 1<=value<=10: raise HTTPException(400,"Maximum file count must be between 1 and 10")
        b.max_files=value
    if "allowed_extensions" in data:
        requested=data["allowed_extensions"]
        if not isinstance(requested,list) or not requested or len(requested)>len(ALLOWED) or any(not isinstance(x,str) or x.lower().lstrip(".") not in ALLOWED for x in requested):
            raise HTTPException(400,"Choose one or more supported file types")
        b.allowed_extensions=",".join(sorted({x.lower().lstrip(".") for x in requested}))
    db.commit(); db.refresh(b); return business_dict(b)

@app.get("/api/qr")
def qr_info(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db); return {"url":b.qr.public_url,"active":b.qr.is_active,"token":b.qr.token}

@app.post("/api/qr/generate")
def qr_generate(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db)
    if not b.qr: b.qr=QRCode(token=secrets.token_urlsafe(18),public_url=f"{settings.public_base_url.rstrip('/')}/upload/{b.business_slug}"); db.commit()
    elif not b.qr.is_active: b.qr.is_active=True; db.commit()
    return {"url":b.qr.public_url,"active":b.qr.is_active}

@app.get("/api/qr/download")
def qr_download(format:str="png",authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db)
    if format not in ("png","pdf"): raise HTTPException(400,"Format must be png or pdf")
    import io, qrcode
    img=qrcode.make(b.qr.public_url)
    if format=="png": out=io.BytesIO(); img.save(out,format="PNG"); out.seek(0); return StreamingResponse(out,media_type="image/png",headers={"Content-Disposition":"attachment; filename=qr-sender.png"})
    from PIL import Image,ImageDraw
    poster=Image.new("RGB",(1000,1200),"white"); qr=img.convert("RGB"); qr.thumbnail((700,700)); poster.paste(qr,((1000-qr.width)//2,100)); ImageDraw.Draw(poster).text((500,880),b.business_name,fill="#132238",anchor="mm"); ImageDraw.Draw(poster).text((500,960),"Scan. Attach. Send.",fill="#3569d4",anchor="mm"); out=io.BytesIO(); poster.save(out,format="PDF"); out.seek(0); return StreamingResponse(out,media_type="application/pdf",headers={"Content-Disposition":"attachment; filename=qr-sender-poster.pdf"})

@app.post("/api/qr/revoke")
def qr_revoke(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db); b.qr.is_active=False; db.commit(); return {"active":False}

@app.get("/api/public/business/{slug}")
def public_business(slug:str,db:Session=Depends(get_db)):
    b=db.scalar(select(Business).where(Business.business_slug==slug))
    if not b or not b.qr or not b.qr.is_active: raise HTTPException(404,"This upload page is unavailable")
    return {"business_name":b.business_name,"logo":b.logo,"slug":slug,"max_file_mb":b.max_file_mb,"max_files":b.max_files,"allowed_extensions":sorted(set(b.allowed_extensions.split(",")) & ALLOWED)}

@app.post("/api/public/upload/{slug}/create")
def create_upload(slug:str,data:dict,db:Session=Depends(get_db)):
    b=db.scalar(select(Business).where(Business.business_slug==slug))
    if not b or not b.qr or not b.qr.is_active: raise HTTPException(404,"This upload page is unavailable")
    limits={"customer_name":180,"customer_phone":40,"order_id":120,"message":2000}
    values={}
    for key,limit in limits.items():
        value=data.get(key)
        if value is not None and (not isinstance(value,str) or len(value)>limit):raise HTTPException(400,f"{key} is invalid or too long")
        values[key]=value
    raw_token=secrets.token_urlsafe(32)
    u=Upload(business_id=b.id,upload_token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),**values);db.add(u);db.commit();db.refresh(u)
    return {"upload_id":u.id,"upload_token":raw_token,"reference_id":f"QS-{u.id:08d}"}

def verify_upload_session(upload:Upload,token:str|None):
    if not token or not upload.upload_token_hash or not hmac.compare_digest(upload.upload_token_hash,hashlib.sha256(token.encode()).hexdigest()):
        raise HTTPException(404,"Upload session not found")

@app.post("/api/public/upload/{slug}/file")
async def upload_file(slug:str,upload_id:int=Form(...),file:UploadFile=File(...),upload_token:str|None=Header(default=None,alias="X-Upload-Token"),db:Session=Depends(get_db)):
    b=db.scalar(select(Business).where(Business.business_slug==slug)); u=db.get(Upload,upload_id)
    if not b or not u or u.business_id!=b.id: raise HTTPException(404,"Upload session not found")
    verify_upload_session(u,upload_token)
    allowed=set(b.allowed_extensions.split(",")) & ALLOWED
    if len(u.files)>=b.max_files: raise HTTPException(413,"Too many files")
    name=safe_name(file.filename); ext=name.rsplit(".",1)[-1].lower() if "." in name else ""
    if ext not in allowed: raise HTTPException(415,"This business does not accept that file type")
    object_key=secrets.token_hex(24); temp_path=None; limit=b.max_file_mb*1024*1024; size=0; digest=hashlib.sha256(); head=b""
    try:
        with tempfile.NamedTemporaryFile(prefix="qr-upload-",delete=False) as temporary:
            temp_path=Path(temporary.name)
            dst=temporary
            while chunk:=await file.read(1024*1024):
                size+=len(chunk)
                if size>limit: raise HTTPException(413,f"Maximum file size is {b.max_file_mb} MB")
                if len(head)<512: head+=chunk[:512-len(head)]
                digest.update(chunk); dst.write(chunk)
        if not size: raise HTTPException(400,"Empty files are not allowed")
        try: validated_mime=validate_payload(temp_path,name,ext,head,size)
        except ValueError as exc: raise HTTPException(415,str(exc))
        storage.put_file(temp_path,object_key)
        f=FileRecord(upload_id=u.id,original_filename=name,storage_filename=object_key,mime_type=validated_mime,file_size=size,checksum=digest.hexdigest(),storage_path=object_key); db.add(f); db.commit(); db.refresh(f)
        return {"id":f.id,"filename":name,"size":size,"checksum":f.checksum}
    except Exception:
        if temp_path: temp_path.unlink(missing_ok=True)
        try: storage.delete(object_key)
        except Exception: pass
        raise
    finally:
        if temp_path: temp_path.unlink(missing_ok=True)

@app.post("/api/public/upload/{slug}/complete")
def complete_upload(slug:str,data:dict,upload_token:str|None=Header(default=None,alias="X-Upload-Token"),db:Session=Depends(get_db)):
    b=db.scalar(select(Business).where(Business.business_slug==slug)); u=db.get(Upload,int(data.get("upload_id",0)))
    if not b or not u or u.business_id!=b.id: raise HTTPException(404,"Upload session not found")
    verify_upload_session(u,upload_token)
    if not u.files: raise HTTPException(400,"Attach at least one file")
    return {"reference_id":f"QS-{u.id:08d}","status":"received"}

@app.get("/api/dashboard/stats")
def stats(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db); uploads=db.scalars(select(Upload).where(Upload.business_id==b.id)).all(); files=[f for u in uploads for f in u.files]; today=datetime.now(timezone.utc).date()
    return {"total_received_files":len(files),"todays_uploads":sum(1 for u in uploads if u.created_at.date()==today),"total_uploads":len(uploads),"pending_downloads":sum(f.download_status=="pending" for f in files),"completed_downloads":sum(f.download_status=="delivered" for f in files),"failed_transfers":sum(f.download_status=="failed" for f in files),"storage_bytes":sum(f.file_size for f in files)}

@app.get("/api/uploads")
def uploads(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db); rows=db.scalars(select(Upload).where(Upload.business_id==b.id).order_by(Upload.created_at.desc())).all()
    return [{"id":u.id,"reference_id":f"QS-{u.id:08d}","customer_name":u.customer_name,"customer_phone":u.customer_phone,"order_id":u.order_id,"message":u.message,"status":u.status,"created_at":u.created_at.isoformat(),"files":[{"id":f.id,"filename":f.original_filename,"size":f.file_size,"status":f.download_status} for f in u.files]} for u in rows]

@app.get("/api/files/{file_id}/thumbnail")
def thumbnail_file(file_id:int,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    uid=owner_id(authorization,db);f=db.get(FileRecord,file_id)
    if not f or f.upload.business.owner_id!=uid:raise HTTPException(404,"File not found")
    if not f.mime_type.startswith("image/"):raise HTTPException(415,"Thumbnail is not available for this file")
    import io
    from PIL import Image,ImageOps
    try:
        with Image.open(io.BytesIO(storage.read_bytes(f.storage_path))) as source:
            image=ImageOps.exif_transpose(source).convert("RGB");image.thumbnail((320,320));out=io.BytesIO();image.save(out,format="JPEG",quality=78,optimize=True)
    except Exception:raise HTTPException(415,"Image thumbnail could not be created")
    return Response(out.getvalue(),media_type="image/jpeg",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'"})

@app.get("/api/uploads/{upload_id}")
def upload_detail(upload_id:int,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    uid=owner_id(authorization,db); u=db.get(Upload,upload_id)
    if not u or u.business.owner_id!=uid: raise HTTPException(404,"Upload not found")
    return {"id":u.id,"reference_id":f"QS-{u.id:08d}","customer_name":u.customer_name,"order_id":u.order_id,"message":u.message,"files":[{"id":f.id,"filename":f.original_filename,"checksum":f.checksum,"status":f.download_status} for f in u.files]}

@app.get("/api/files/{file_id}/download")
def owner_download_file(file_id:int,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    uid=owner_id(authorization,db);f=db.get(FileRecord,file_id)
    if not f or f.upload.business.owner_id!=uid:raise HTTPException(404,"File not found")
    if not storage.exists(f.storage_path):raise HTTPException(410,"File is no longer available")
    headers={"Content-Disposition":f"attachment; filename*=UTF-8''{quote(f.original_filename,safe='')}","X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"}
    return Response(storage.read_bytes(f.storage_path),media_type=f.mime_type,headers=headers)

@app.get("/api/files/{file_id}/preview")
def preview_file(file_id:int,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    uid=owner_id(authorization,db); f=db.get(FileRecord,file_id)
    if not f or f.upload.business.owner_id!=uid: raise HTTPException(404,"File not found")
    if f.mime_type not in {"image/jpeg","image/png","image/webp","image/gif","application/pdf","video/mp4","video/webm","video/quicktime","text/plain; charset=utf-8"}:
        raise HTTPException(415,"Preview is not available for this file type")
    if not storage.exists(f.storage_path): raise HTTPException(410,"File is no longer available")
    headers={"Content-Disposition":f"inline; filename*=UTF-8''{quote(f.original_filename,safe="")}","X-Content-Type-Options":"nosniff","Content-Security-Policy":"sandbox; default-src 'none'"}
    return Response(storage.read_bytes(f.storage_path),media_type=f.mime_type,headers=headers)

@app.delete("/api/uploads/{upload_id}")
def delete_upload(upload_id:int,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    uid=owner_id(authorization,db); u=db.get(Upload,upload_id)
    if not u or u.business.owner_id!=uid: raise HTTPException(404,"Upload not found")
    for f in u.files: storage.delete(f.storage_path)
    db.delete(u); db.commit(); return {"deleted":True}

@app.post("/api/receiver/register")
def receiver_register(data:dict,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db); name=str(data.get("device_name","This computer")).strip()
    if not name or len(name)>180: raise HTTPException(400,"Device name is required and must be 180 characters or fewer")
    if len(db.scalars(select(Receiver).where(Receiver.business_id==b.id)).all())>=5: raise HTTPException(409,"This business already has the maximum of 5 registered receivers")
    raw=secrets.token_urlsafe(36); rec=Receiver(business_id=b.id,device_name=name,device_token_hash=hashlib.sha256(raw.encode()).hexdigest(),is_connected=False,last_seen=None); db.add(rec); db.commit(); db.refresh(rec); return {"receiver_id":rec.id,"device_token":raw}

@app.get("/api/receivers")
def list_receivers(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db)
    return [{"id":r.id,"device_name":r.device_name,"is_connected":bool(r.last_seen and (now()-r.last_seen).total_seconds()<30),"last_seen":r.last_seen.isoformat() if r.last_seen else None} for r in db.scalars(select(Receiver).where(Receiver.business_id==b.id).order_by(Receiver.id.desc())).all()]

def get_receiver(authorization,db):
    if not authorization or not authorization.startswith("Bearer "): raise HTTPException(401,"Receiver token required")
    digest=hashlib.sha256(authorization[7:].encode()).hexdigest(); rec=db.scalar(select(Receiver).where(Receiver.device_token_hash==digest))
    if not rec: raise HTTPException(401,"Invalid receiver token")
    return rec

@app.delete("/api/receiver/{receiver_id}")
def receiver_revoke(receiver_id:int,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    b=business_for(owner_id(authorization,db),db);receiver=db.scalar(select(Receiver).where(Receiver.id==receiver_id,Receiver.business_id==b.id))
    if not receiver:raise HTTPException(404,"Receiver not found")
    db.delete(receiver);db.commit();return {"revoked":True}

@app.post("/api/receiver/connect")
def receiver_connect(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    r=get_receiver(authorization,db); r.is_connected=True;r.last_seen=now();db.commit(); return {"connected":True}

@app.get("/api/receiver/pending")
def receiver_pending(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    r=get_receiver(authorization,db); r.is_connected=True;r.last_seen=now();db.commit()
    rows=db.scalars(select(FileRecord).join(Upload).where(Upload.business_id==r.business_id,FileRecord.download_status.in_(["pending","downloading"]))).all()
    return [{"id":f.id,"upload_id":f.upload_id,"filename":f.original_filename,"size":f.file_size,"checksum":f.checksum,"customer_name":f.upload.customer_name,"order_id":f.upload.order_id} for f in rows]

@app.get("/api/receiver/download/{file_id}")
def receiver_download(file_id:int,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    r=get_receiver(authorization,db); f=db.get(FileRecord,file_id)
    if not f or f.upload.business_id!=r.business_id: raise HTTPException(404,"File not found")
    if not storage.exists(f.storage_path): raise HTTPException(410,"File is no longer available")
    f.download_status="downloading";db.commit(); return Response(storage.read_bytes(f.storage_path),media_type="application/octet-stream",headers={"Content-Disposition":f"attachment; filename*=UTF-8''{quote(f.original_filename,safe='')}","X-Checksum-SHA256":f.checksum,"X-Content-Type-Options":"nosniff"})

@app.post("/api/receiver/acknowledge/{file_id}")
def receiver_ack(file_id:int,data:dict,authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    r=get_receiver(authorization,db); f=db.get(FileRecord,file_id)
    if not f or f.upload.business_id!=r.business_id: raise HTTPException(404,"File not found")
    if data.get("checksum")!=f.checksum: f.download_status="failed";db.commit();raise HTTPException(400,"Checksum mismatch")
    f.download_status="delivered";r.last_seen=now();r.is_connected=True
    db.flush()
    f.upload.status="delivered" if all(item.download_status=="delivered" for item in f.upload.files) else "pending"
    db.commit();return {"delivered":True}

@app.post("/api/receiver/heartbeat")
def receiver_heartbeat(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    r=get_receiver(authorization,db);r.last_seen=now();r.is_connected=True;db.commit();return {"ok":True}

@app.websocket("/ws/receiver")
async def ws_receiver(ws:WebSocket,token:str):
    db=SessionLocal()
    valid=db.scalar(select(Receiver).where(Receiver.device_token_hash==hashlib.sha256(token.encode()).hexdigest()))
    db.close()
    if not valid:
        await ws.close(code=1008); return
    await ws.accept(); await ws.send_json({"type":"connected","message":"Receiver should poll /api/receiver/pending for durable delivery"})
    try:
        while True: await ws.receive_text()
    except WebSocketDisconnect: pass
