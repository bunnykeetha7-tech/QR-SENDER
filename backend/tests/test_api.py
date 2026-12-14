import os, tempfile
from pathlib import Path
TEST_DIR = Path(tempfile.mkdtemp(prefix="qr-sender-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DIR / 'test_qr_sender.db'}"
os.environ["STORAGE_DIR"] = str(TEST_DIR / "storage")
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
        upload_headers={"X-Upload-Token":session.json()['upload_token']}
        data={"upload_id":str(session.json()['upload_id'])}
        f=c.post(f'/api/public/upload/{slug}/file',headers=upload_headers,data=data,files={"file":("hello.txt",b"hello qr sender","text/plain")});assert f.status_code==200,f.text
        f2=c.post(f'/api/public/upload/{slug}/file',headers=upload_headers,data=data,files={"file":("second.txt",b"second image-independent file","text/plain")});assert f2.status_code==200,f2.text
        assert c.post(f'/api/public/upload/{slug}/complete',headers=upload_headers,json={"upload_id":session.json()['upload_id']}).status_code==200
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

def test_business_upload_policy_and_receiver_registration():
    with TestClient(app) as c:
        email=f"policy-{os.urandom(4).hex()}@example.com"
        auth=c.post('/api/auth/register',json={"name":"Policy Owner","email":email,"password":"a-secure-test-password"})
        h={"Authorization":"Bearer "+auth.json()['access_token']}
        b=c.post('/api/business',headers=h,json={"business_name":"Policy Shop"}).json()
        changed=c.put('/api/business/settings',headers=h,json={"max_file_mb":1,"max_files":2,"allowed_extensions":["txt"]})
        assert changed.status_code==200,changed.text
        assert changed.json()['max_file_mb']==1 and changed.json()['max_files']==2
        assert changed.json()['allowed_extensions']==["txt"]
        public=c.get('/api/public/business/'+b['business_slug']).json()
        assert public['max_file_mb']==1 and public['allowed_extensions']==["txt"]
        invalid=c.put('/api/business/settings',headers=h,json={"max_file_mb":51})
        assert invalid.status_code==400
        receiver=c.post('/api/receiver/register',headers=h,json={"device_name":"Front counter"})
        assert receiver.status_code==200
        assert len(receiver.json()['device_token'])>=40
        assert c.get('/api/receivers',headers=h).json()[0]['device_name']=="Front counter"

def test_password_change_and_qr_reactivation_keep_the_permanent_url():
    with TestClient(app) as c:
        email=f"account-{os.urandom(4).hex()}@example.com"
        old="a-secure-test-password";new="a-different-secure-password"
        auth=c.post('/api/auth/register',json={"name":"Account Owner","email":email,"password":old})
        h={"Authorization":"Bearer "+auth.json()['access_token']}
        business=c.post('/api/business',headers=h,json={"business_name":"Permanent QR Shop"}).json()
        url=business['public_url']
        assert c.post('/api/qr/revoke',headers=h).json()['active'] is False
        assert c.get('/api/public/business/'+business['business_slug']).status_code==404
        regenerated=c.post('/api/qr/generate',headers=h).json()
        assert regenerated['active'] is True and regenerated['url']==url
        changed=c.post('/api/auth/change-password',headers=h,json={"current_password":old,"new_password":new})
        assert changed.status_code==200
        assert c.post('/api/auth/login',json={"email":email,"password":old}).status_code==401
        assert c.post('/api/auth/login',json={"email":email,"password":new}).status_code==200
