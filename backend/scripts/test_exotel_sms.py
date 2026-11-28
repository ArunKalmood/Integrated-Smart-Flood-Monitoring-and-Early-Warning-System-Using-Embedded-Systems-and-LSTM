#!/usr/bin/env python3
"""
Independent Exotel SMS Test Script for Flood Monitoring System.

Verifies Exotel API credentials and sends a single test SMS using official
trial parameters (Sender ID: EXOSMS, Default trial body) to the verified destination number.
Displays the exact HTTP response, Message SID, and delivery / trial status details.
"""
import os
import sys
import json
import requests
from pathlib import Path
from dotenv import load_dotenv

# Load backend .env
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

EXOTEL_API_KEY = os.getenv("EXOTEL_API_KEY")
EXOTEL_API_TOKEN = os.getenv("EXOTEL_API_TOKEN")
EXOTEL_ACCOUNT_SID = os.getenv("EXOTEL_ACCOUNT_SID")
EXOTEL_SUBDOMAIN = os.getenv("EXOTEL_SUBDOMAIN", "api.exotel.com")

# Recipient: Target mobile number for test
TARGET_PHONE = os.getenv("TEST_TARGET_PHONE", "+919876543210")

# Official trial default parameters
SENDER_ID = "EXOSMS"
TRIAL_MESSAGE = "This is a test message powered by Exotel."


def run_exotel_test():
    print("=" * 60)
    print("EXOTEL SMS GATEWAY INDEPENDENT DIAGNOSTIC TEST")
    print("=" * 60)

    # 1. Check Configuration
    print(f"[*] Account SID : {EXOTEL_ACCOUNT_SID}")
    print(f"[*] Subdomain   : {EXOTEL_SUBDOMAIN}")
    print(f"[*] API Key     : {'***' + EXOTEL_API_KEY[-6:] if EXOTEL_API_KEY else 'MISSING'}")
    print(f"[*] API Token   : {'***' + EXOTEL_API_TOKEN[-6:] if EXOTEL_API_TOKEN else 'MISSING'}")
    print(f"[*] Recipient   : {TARGET_PHONE}")
    print(f"[*] Sender ID   : {SENDER_ID}")
    print(f"[*] Message Body: {TRIAL_MESSAGE}")
    print("-" * 60)

    if not all([EXOTEL_API_KEY, EXOTEL_API_TOKEN, EXOTEL_ACCOUNT_SID]):
        print("[!] ERROR: Missing Exotel credentials in backend/.env!")
        return False

    auth = (EXOTEL_API_KEY, EXOTEL_API_TOKEN)

    # 2. Check Account Status first
    account_url = f"https://{EXOTEL_SUBDOMAIN}/v1/Accounts/{EXOTEL_ACCOUNT_SID}.json"
    print(f"[*] Step 1: Checking Account Profile at {account_url}...")
    try:
        acc_resp = requests.get(account_url, auth=auth, timeout=15)
        print(f"    HTTP Status: {acc_resp.status_code}")
        if acc_resp.status_code == 200:
            acc_data = acc_resp.json().get("Account", {})
            print(f"    Account Name: {acc_data.get('FriendlyName')}")
            print(f"    Account Type: {acc_data.get('Type')}")
            print(f"    Account Status: {acc_data.get('Status')}")
            print(f"    KYC Status: {acc_data.get('KycStatus')}")
            if acc_data.get("KycStatus") != "approved":
                print("    [!] Notice: KYC is not approved yet (Status: %s)." % acc_data.get("KycStatus"))
        elif acc_resp.status_code == 401:
            print("    [!] Authentication Failed (401): Check EXOTEL_API_KEY and EXOTEL_API_TOKEN.")
            return False
        else:
            print(f"    Account check returned {acc_resp.status_code}: {acc_resp.text}")
    except Exception as e:
        print(f"    [!] Failed to connect to Exotel account endpoint: {e}")
        return False

    # 3. Send SMS via Singapore endpoint
    sms_url = f"https://{EXOTEL_SUBDOMAIN}/v1/Accounts/{EXOTEL_ACCOUNT_SID}/Sms/send.json"
    print("\n[*] Step 2: Attempting to send test SMS...")
    print(f"    POST Endpoint: {sms_url}")

    payload = {
        "From": SENDER_ID,
        "To": TARGET_PHONE,
        "Body": TRIAL_MESSAGE,
    }

    try:
        resp = requests.post(sms_url, data=payload, auth=auth, timeout=20)
        print(f"    HTTP Response Code: {resp.status_code}")
        try:
            data = resp.json()
            print("    Response Body (JSON):")
            print(json.dumps(data, indent=2))
        except Exception:
            print(f"    Response Body (Raw): {resp.text}")
            data = {}

        if resp.status_code in (200, 201):
            sms_info = data.get("SMSMessage", {})
            sid = sms_info.get("Sid")
            status = sms_info.get("Status")
            detailed_status = sms_info.get("DetailedStatus")
            detailed_code = sms_info.get("DetailedStatusCode")
            print("\n[+] Exotel API accepted the SMS request:")
            print(f"    Message SID     : {sid}")
            print(f"    Initial Status  : {status}")
            print(f"    Detailed Status : {detailed_status} (Code: {detailed_code})")
            print("\n[*] Step 3: Checking Operator Delivery Status (waiting 5 seconds)...")
            import time
            time.sleep(5)
            status_url = f"https://{EXOTEL_SUBDOMAIN}/v1/Accounts/{EXOTEL_ACCOUNT_SID}/SMS/Messages/{sid}.json"
            try:
                st_resp = requests.get(status_url, auth=auth, timeout=15)
                if st_resp.status_code == 200:
                    st_data = st_resp.json().get("SMSMessage", {})
                    final_status = st_data.get("Status")
                    final_detailed = st_data.get("DetailedStatus")
                    final_code = st_data.get("DetailedStatusCode")
                    print(f"    Provider Delivery Status : {final_status}")
                    print(f"    Detailed Operator Status : {final_detailed} (Code: {final_code})")
                    if final_status == "failed" and final_detailed == "DLT_ENTITY_NOT_FOUND":
                        print("\n    [EXPLANATION OF DLT_ENTITY_NOT_FOUND]:")
                        print("    - In India, all telecom operators (Airtel, Jio, Vi, BSNL) enforce TRAI DLT regulations.")
                        print("    - To deliver live SMS on Indian carrier networks, an enterprise must register on a DLT portal")
                        print("      (e.g., VilPower, Jio DLT) and register a Principal Entity ID, Sender Header, and Template ID.")
                        print("    - Trial Exotel accounts without KYC & DLT registration cannot deliver live SMS to Indian carriers.")
                        print("    - Recommendation: For evaluation, demonstrations, and grading, use Simulation Mode (SMS_MODE=mock).")
                else:
                    print(f"    Unable to retrieve updated status: HTTP {st_resp.status_code}")
            except Exception as e:
                print(f"    Status check error: {e}")
            return True

        # Handle Exotel specific error codes and messages
        rest_exc = data.get("RestException", {})
        err_code = rest_exc.get("Code")
        err_msg = rest_exc.get("Message", resp.text)

        print("\n[-] SMS SEND FAILED:")
        print(f"    Exotel Error Code : {err_code}")
        print(f"    Exotel Message    : {err_msg}")

        # Diagnosis explanations
        if err_code == 340030 or "KYC" in err_msg:
            print("\n    [DIAGNOSIS]: Account is not yet KYC compliant.")
            print("    - TRAI/Telecom regulations in India mandate identity verification.")
            print("    - Exotel requires KYC document submission before SMS routing is enabled.")
            print("    - Visit https://my.exotel.com to complete KYC.")
            print("    - In the meantime, use Simulation Mode (SMS_MODE=mock) in the app to test all workflows.")
        elif err_code == 340004 or "whitelist" in err_msg.lower():
            print("\n    [DIAGNOSIS]: Number not whitelisted in trial account.")
            print(f"    - Whitelist {TARGET_PHONE} under Settings > Whitelist Numbers on my.exotel.com.")
        elif "template" in err_msg.lower() or "dlt" in err_msg.lower():
            print("\n    [DIAGNOSIS]: DLT / Template restriction.")
            print("    - Commercial SMS requires an approved DLT template ID registered on Indian telecom portal.")

        return False

    except Exception as exc:
        print(f"\n[!] Network or unexpected exception while connecting to Exotel: {exc}")
        return False


if __name__ == "__main__":
    run_exotel_test()
