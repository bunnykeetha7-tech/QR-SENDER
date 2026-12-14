import os, tempfile
os.environ["DATABASE_URL"]="sqlite:///./test_qr_sender.db"
os.environ["STORAGE_DIR"]="./test_storage"
from fastapi.testclient import TestClient
from app.main import app

def test_registration_business_upload_queue_and_stats():
    with TestClient(app) as c:
        email=f"test-{os.urandom(4).hex()}@example.com"
        r=c.post('/api/auth/register',json={"name":"Test Owner","email":email,"password":"a-secure-test-password"});assert r.status_code==200,r.text
        h={"Authorization":"Bearer "+r.json()['access_token']}
        b=c.post('/api/business',headers=h,json={"business_name":"Test Print Shop"});assert b.status_code==200,b.text
        slug=b.json()['business_slug'];assert c.get('/api/public/business/'+slug).status_code==200
        session=c.post(f'/api/public/upload/{slug}/create',json={"customer_name":"Customer","order_id":"42"});assert session.status_code==200
        data={"upload_id":str(session.json()['upload_id'])}
        f=c.post(f'/api/public/upload/{slug}/file',data=data,files={"file":("hello.txt",b"hello qr sender","text/plain")});assert f.status_code==200,f.text
        f2=c.post(f'/api/public/upload/{slug}/file',data=data,files={"file":("second.txt",b"second image-independent file","text/plain")});assert f2.status_code==200,f2.text
        assert c.post(f'/api/public/upload/{slug}/complete',json={"upload_id":session.json()['upload_id']}).status_code==200
        assert c.get('/api/dashboard/stats',headers=h).json()['total_received_files']==2
        reg=c.post('/api/receiver/register',headers=h,json={"device_name":"CI"});assert reg.status_code==200
        rh={"Authorization":"Bearer "+reg.json()['device_token']};pending=c.get('/api/receiver/pending',headers=rh).json();assert len(pending)==2
        first=c.get(f"/api/receiver/download/{pending[0]['id']}",headers=rh);assert first.content in (b"hello qr sender",b"second image-independent file")
        assert c.post(f"/api/receiver/acknowledge/{pending[0]['id']}",headers=rh,json={"checksum":pending[0]['checksum']}).status_code==200
        assert c.get('/api/uploads',headers=h).json()[0]['status']=='pending'
        pending=c.get('/api/receiver/pending',headers=rh).json();assert len(pending)==1
        last=c.get(f"/api/receiver/download/{pending[0]['id']}",headers=rh);assert last.status_code==200
        assert c.post(f"/api/receiver/acknowledge/{pending[0]['id']}",headers=rh,json={"checksum":pending[0]['checksum']}).status_code==200
        assert c.get('/api/dashboard/stats',headers=h).json()['completed_downloads']==2
        assert c.get('/api/uploads',headers=h).json()[0]['status']=='delivered'
