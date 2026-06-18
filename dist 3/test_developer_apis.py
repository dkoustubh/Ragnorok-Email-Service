import base64
import requests
import sys

BASE_URL = "http://192.168.11.86"
API_URL = f"{BASE_URL}/api/v1"

def log_test(name, success, info=""):
    status = "SUCCESS" if success else "FAILED"
    print(f"[{status}] {name} {f'({info})' if info else ''}")
    if not success:
        sys.exit(1)

def run_tests():
    print("Starting Developer API verification tests...")
    
    # 1. Healthz
    try:
        res = requests.get(f"{BASE_URL}/healthz", timeout=5)
        log_test("GET /healthz", res.status_code == 200 and res.json() == {"status": "ok"}, f"status: {res.status_code}")
    except Exception as e:
        log_test("GET /healthz", False, str(e))

    # 2. POST /api/v1/clients
    try:
        client_data = {"client_name": "Developer Corp LLC", "emails": ["dev@devcorp.com"]}
        res = requests.post(f"{API_URL}/clients", json=client_data, timeout=5)
        data = res.json()
        log_test("POST /api/v1/clients", res.status_code == 200 and "id" in data, f"id: {data.get('id')}")
        client_id = data["id"]
    except Exception as e:
        log_test("POST /api/v1/clients", False, str(e))

    # 3. GET /api/v1/clients/by-name/{client_name}
    try:
        res = requests.get(f"{API_URL}/clients/by-name/Developer Corp LLC", timeout=5)
        data = res.json()
        log_test("GET /api/v1/clients/by-name/{client_name}", res.status_code == 200 and data.get("id") == client_id, f"name: {data.get('client_name')}")
    except Exception as e:
        log_test("GET /api/v1/clients/by-name/{client_name}", False, str(e))

    # 4. POST /api/v1/emails (nested creation)
    try:
        email_data = {
            "client_name": "Developer Corp LLC",
            "client_emails": ["dev@devcorp.com", "billing@devcorp.com"],
            "user_name": "John Developer",
            "user_email": "john.dev@devcorp.com",
            "email_body_text": "Please analyze the attached project specifications.",
            "signature": "Regards, John",
            "documents": [
                {
                    "document_base64": base64.b64encode(b"Mock PDF content").decode("utf-8"),
                    "document_type": "pdf",
                    "document_name": "spec.pdf",
                    "is_valid": True
                }
            ]
        }
        res = requests.post(f"{API_URL}/emails", json=email_data, timeout=5)
        data = res.json()
        
        success = (
            res.status_code == 200 and 
            "email" in data and 
            data["email"].get("email_table_id") is not None and 
            len(data.get("documents", [])) > 0
        )
        log_test("POST /api/v1/emails (nested creation)", success, f"email_table_id: {data.get('email', {}).get('email_table_id')}")
        email_table_id = data["email"]["email_table_id"]
        doc_id = data["documents"][0]["doc_id"]
    except Exception as e:
        log_test("POST /api/v1/emails", False, str(e))

    # 5. POST /api/v1/emails/{email_table_id}/markdown
    try:
        md_data = {
            "content_md": "# Project Specifications Summary\nThis looks clean.",
            "doc_id": doc_id
        }
        res = requests.post(f"{API_URL}/emails/{email_table_id}/markdown", json=md_data, timeout=5)
        data = res.json()
        log_test("POST /api/v1/emails/{email_table_id}/markdown", res.status_code == 200 and "md_id" in data, f"md_id: {data.get('md_id')}")
        md_id = data["md_id"]
    except Exception as e:
        log_test("POST /api/v1/emails/{email_table_id}/markdown", False, str(e))

    # 6. GET /api/v1/emails/{email_table_id}
    try:
        res = requests.get(f"{API_URL}/emails/{email_table_id}", timeout=5)
        data = res.json()
        success = (
            res.status_code == 200 and 
            data.get("email", {}).get("email_table_id") == email_table_id and 
            len(data.get("markdowns", [])) > 0
        )
        log_test("GET /api/v1/emails/{email_table_id}", success, f"client: {data.get('client', {}).get('client_name')}")
    except Exception as e:
        log_test("GET /api/v1/emails/{email_table_id}", False, str(e))

    # 7. POST /api/v1/emails/{email_table_id}/documents
    try:
        doc_data = {
            "document_base64": base64.b64encode(b"Second doc contents").decode("utf-8"),
            "document_type": "txt",
            "document_name": "notes.txt",
            "is_valid": True
        }
        res = requests.post(f"{API_URL}/emails/{email_table_id}/documents", json=doc_data, timeout=5)
        data = res.json()
        log_test("POST /api/v1/emails/{email_table_id}/documents", res.status_code == 200 and "doc_id" in data, f"new_doc_id: {data.get('doc_id')}")
        second_doc_id = data["doc_id"]
    except Exception as e:
        log_test("POST /api/v1/emails/{email_table_id}/documents", False, str(e))

    # 8. GET /api/v1/emails/{email_table_id}/documents
    try:
        res = requests.get(f"{API_URL}/emails/{email_table_id}/documents", timeout=5)
        data = res.json()
        success = res.status_code == 200 and len(data) >= 2 and "document_blob_base64" in data[0]
        log_test("GET /api/v1/emails/{email_table_id}/documents", success, f"docs count: {len(data)}")
    except Exception as e:
        log_test("GET /api/v1/emails/{email_table_id}/documents", False, str(e))

    # 9. GET /api/v1/emails/documents/{document_id}/markdown
    try:
        res = requests.get(f"{API_URL}/emails/documents/{doc_id}/markdown", timeout=5)
        data = res.json()
        log_test("GET /api/v1/emails/documents/{document_id}/markdown", res.status_code == 200 and data.get("md_id") == md_id, f"content_md: {data.get('content_md')[:20]}...")
    except Exception as e:
        log_test("GET /api/v1/emails/documents/{document_id}/markdown", False, str(e))

    # 10. PATCH /api/v1/documents/{doc_id}/invalidate
    try:
        res = requests.patch(f"{API_URL}/documents/{second_doc_id}/invalidate", timeout=5)
        data = res.json()
        log_test("PATCH /api/v1/documents/{doc_id}/invalidate", res.status_code == 200 and data.get("is_valid") is False, f"doc_id: {second_doc_id}")
    except Exception as e:
        log_test("PATCH /api/v1/documents/{doc_id}/invalidate", False, str(e))

    # 11. POST /api/v1/analyses
    try:
        analysis_data = {
            "md_id": md_id,
            "domain_name": "engineering",
            "summary": "Engineering review: specs are valid.",
            "gap_analysis": "No gaps found.",
            "comparative_analysis": "Consistent with industry standards."
        }
        res = requests.post(f"{API_URL}/analyses", json=analysis_data, timeout=5)
        data = res.json()
        log_test("POST /api/v1/analyses", res.status_code == 200 and "analysis_id" in data, f"analysis_id: {data.get('analysis_id')}")
        analysis_id = data["analysis_id"]
    except Exception as e:
        log_test("POST /api/v1/analyses", False, str(e))

    # 12. GET /api/v1/markdowns/{md_id}/analyses
    try:
        res = requests.get(f"{API_URL}/markdowns/{md_id}/analyses", timeout=5)
        data = res.json()
        log_test("GET /api/v1/markdowns/{md_id}/analyses", res.status_code == 200 and len(data) > 0 and data[0]["analysis_id"] == analysis_id, f"analyses count: {len(data)}")
    except Exception as e:
        log_test("GET /api/v1/markdowns/{md_id}/analyses", False, str(e))

    # 13. POST /api/v1/domains
    try:
        domain_data = {
            "domain_name": "legal",
            "prompt": "You are a legal expert analyzer."
        }
        res = requests.post(f"{API_URL}/domains", json=domain_data, timeout=5)
        data = res.json()
        log_test("POST /api/v1/domains", res.status_code == 200 and "domain_id" in data, f"domain_id: {data.get('domain_id')}")
    except Exception as e:
        log_test("POST /api/v1/domains", False, str(e))

    # 14. GET /api/v1/domains/{domain_name}
    try:
        res = requests.get(f"{API_URL}/domains/legal", timeout=5)
        data = res.json()
        log_test("GET /api/v1/domains/{domain_name}", res.status_code == 200 and data.get("domain_name") == "legal", f"prompt: {data.get('prompt')}")
    except Exception as e:
        log_test("GET /api/v1/domains/{domain_name}", False, str(e))

    # 15. GET /api/v1/domains
    try:
        res = requests.get(f"{API_URL}/domains", timeout=5)
        data = res.json()
        log_test("GET /api/v1/domains", res.status_code == 200 and len(data) >= 2, f"domains count: {len(data)}")
    except Exception as e:
        log_test("GET /api/v1/domains", False, str(e))

    # 16. DELETE /api/v1/documents/delete/invalid
    try:
        res = requests.delete(f"{API_URL}/documents/delete/invalid", timeout=5)
        data = res.json()
        log_test("DELETE /api/v1/documents/delete/invalid", res.status_code == 200 and data.get("deleted_count") >= 1, f"deleted: {data.get('deleted_count')}")
    except Exception as e:
        log_test("DELETE /api/v1/documents/delete/invalid", False, str(e))

    print("\nAll Developer API verification tests passed successfully!")

if __name__ == "__main__":
    run_tests()
