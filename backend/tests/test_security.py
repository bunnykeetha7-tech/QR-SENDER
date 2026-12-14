import os
import random
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from PIL import Image
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app

def audit_client():
    return TestClient(app,client=(f"198.51.100.{random.randint(1,254)}",54321))

def owner(c, label="A"):
    email=f"audit-{label}-{uuid4().hex}@example.test"
    auth=c.post("/api/auth/register",json={"name":"Audit Owner","email":email,"password":"strong-audit-password"})
    assert auth.status_code==200
    h={"Authorization":"Bearer "+auth.json()["access_token"]}
    business=c.post("/api/business",headers=h,json={"business_name":f"Audit Shop {label} {uuid4().hex[:6]}"})
    assert business.status_code==200
    return h,business.json()["business_slug"]

def upload_text(c,slug,name="note.txt",content=b"safe test content"):
    session=c.post(f"/api/public/upload/{slug}/create",json={"customer_name":"Test"}).json()
    return c.post(f"/api/public/upload/{slug}/file",headers={"X-Upload-Token":session["upload_token"]},data={"upload_id":str(session["upload_id"])},files={"file":(name,content,"application/octet-stream")})

def test_auth_is_required_and_tampered_and_logged_out_tokens_are_rejected():
    with audit_client() as c:
        assert c.get("/api/business/me").status_code==401
        h,_=owner(c)
        assert c.get("/api/auth/me",headers={"Authorization":h["Authorization"]+"x"}).status_code==401
        assert c.post("/api/auth/logout",headers=h).status_code==200
        assert c.get("/api/business/me",headers=h).status_code==401

def test_cross_business_file_and_dashboard_access_are_isolated():
    with audit_client() as c:
        owner_a,slug_a=owner(c,"one"); owner_b,_=owner(c,"two")
        result=upload_text(c,slug_a)
        assert result.status_code==200,result.text
        file_id=result.json()["id"]
        assert c.get(f"/api/files/{file_id}/preview",headers=owner_b).status_code==404
        assert c.get(f"/api/files/{file_id}/download",headers=owner_b).status_code==404
        assert c.get(f"/api/uploads/{result.json().get('upload_id',1)}",headers=owner_b).status_code==404
        receiver_response=c.post("/api/receiver/register",headers=owner_b,json={"device_name":"isolated"})
        receiver=receiver_response.json();rh={"Authorization":"Bearer "+receiver["device_token"]}
        assert c.get(f"/api/receiver/download/{file_id}",headers=rh).status_code==404
        assert c.delete(f"/api/receiver/{receiver['receiver_id']}",headers=owner_a).status_code==404
        assert c.delete(f"/api/receiver/{receiver['receiver_id']}",headers=owner_b).status_code==200
        assert c.get("/api/receiver/pending",headers=rh).status_code==401
        assert c.get("/api/dashboard/stats",headers=owner_b).json()["total_received_files"]==0

def test_injection_path_traversal_double_extension_and_mime_spoofing_are_rejected_or_neutralized():
    with audit_client() as c:
        _,slug=owner(c)
        injected=c.get("/api/public/business/%27%20OR%201%3D1--")
        assert injected.status_code==404
        bad=upload_text(c,slug,"photo.png",b"<script>alert(1)</script>")
        assert bad.status_code==415
        buf=BytesIO();Image.new("RGB",(2,2),"red").save(buf,format="JPEG")
        double=upload_text(c,slug,"run.exe.jpg",buf.getvalue())
        assert double.status_code==415
        traversal=upload_text(c,slug,"..\\..\\private.txt",b"safe")
        assert traversal.status_code==200,traversal.text
        assert traversal.json()["filename"]=="private.txt"

def test_oversized_upload_is_rejected_and_preview_is_authorized_and_nosniff():
    with audit_client() as c:
        h,slug=owner(c)
        settings_response=c.put("/api/business/settings",headers=h,json={"max_file_mb":1})
        assert settings_response.status_code==200
        session=c.post(f"/api/public/upload/{slug}/create",json={}).json()
        upload_headers={"X-Upload-Token":session["upload_token"]}
        assert c.post(f"/api/public/upload/{slug}/file",headers={"X-Upload-Token":"wrong"},data={"upload_id":str(session["upload_id"])},files={"file":("note.txt",b"safe","text/plain")}).status_code==404
        try:
            big=c.post(f"/api/public/upload/{slug}/file",headers=upload_headers,data={"upload_id":str(session["upload_id"])},files={"file":("large.txt",b"x"*(1024*1024+1),"text/plain")})
            assert big.status_code==413
        finally: settings.max_file_mb=50
        buf=BytesIO();Image.new("RGB",(3,3),"blue").save(buf,format="PNG")
        result=upload_text(c,slug,"preview.png",buf.getvalue())
        assert result.status_code==200,result.text
        preview=c.get(f"/api/files/{result.json()['id']}/preview",headers=h)
        assert preview.status_code==200 and preview.headers["content-type"].startswith("image/png")
        owner_copy=c.get(f"/api/files/{result.json()['id']}/download",headers=h)
        assert owner_copy.status_code==200 and owner_copy.content==buf.getvalue()
        assert owner_copy.headers["content-disposition"].startswith("attachment;")
        assert preview.headers["x-content-type-options"]=="nosniff"
        assert "sandbox" in preview.headers["content-security-policy"]
        thumb=c.get(f"/api/files/{result.json()['id']}/thumbnail",headers=h)
        assert thumb.status_code==200 and thumb.headers["content-type"]=="image/jpeg"
        assert c.get(f"/api/files/{result.json()['id']}/preview").status_code==401
        assert c.get(f"/api/files/{result.json()['id']}/download").status_code==401
        assert c.get(f"/api/files/{result.json()['id']}/thumbnail").status_code==401
        pdf=upload_text(c,slug,"sample.pdf",b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF")
        assert pdf.status_code==200,pdf.text
        pdf_preview=c.get(f"/api/files/{pdf.json()['id']}/preview",headers=h)
        assert pdf_preview.status_code==200 and pdf_preview.headers["content-type"]=="application/pdf"

def test_rate_limit_cors_and_security_headers():
    with audit_client() as c:
        statuses=[c.post("/api/auth/login",json={"email":"nobody@example.test","password":"wrong"}).status_code for _ in range(13)]
        assert statuses[:12]==[401]*12 and statuses[12]==429
        blocked=c.options("/api/auth/login",headers={"Origin":"https://untrusted.example","Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"content-type"})
        assert "access-control-allow-origin" not in blocked.headers
        same_site_guard=c.get("/api/auth/me",headers={"Origin":"https://untrusted.example"})
        assert "access-control-allow-origin" not in same_site_guard.headers
        assert statuses[12]==c.post("/api/auth/login",headers={"X-Forwarded-For":"203.0.113.9"},json={"email":"another@example.test","password":"wrong"}).status_code==429
        source=Path(__file__).parents[2]/"frontend"/"src"/"main.jsx"
        frontend=source.read_text(encoding="utf-8")
        assert "dangerouslySetInnerHTML" not in frontend and ".innerHTML" not in frontend
        health=c.get("/api/health")
        assert health.headers["x-frame-options"]=="DENY"
        assert health.headers["x-content-type-options"]=="nosniff"

