import os
import sys

def main():
    print("=" * 60)
    print("Ragnarok Outlook COM Diagnostic Tool")
    print("=" * 60)
    
    # 1. OS check
    print(f"OS: {os.name} ({sys.platform})")
    if os.name != "nt":
        print("[FAIL] This tool is only for Windows PCs where Outlook Desktop is used.")
        input("\nPress any key to exit...")
        return

    # 2. Check imports
    try:
        import pythoncom
        import win32com.client
        print("[OK] pywin32 library is installed and imported successfully.")
    except ImportError as e:
        print("[FAIL] pywin32 is NOT installed.")
        print("Please run: venv\\Scripts\\pip install pywin32")
        input("\nPress any key to exit...")
        return

    # 3. Check Outlook COM dispatch
    try:
        pythoncom.CoInitialize()
        print("Connecting to Outlook...")
        outlook = win32com.client.Dispatch("Outlook.Application")
        print("[OK] Successfully created Outlook.Application COM object.")
    except Exception as e:
        print(f"[FAIL] Could not dispatch Outlook.Application: {e}")
        print("\nTroubleshooting:")
        print("  1. Ensure Microsoft Outlook is installed on this PC.")
        print("  2. Ensure Microsoft Outlook is currently OPEN and running.")
        print("  3. Check for Privilege Mismatch:")
        print("     - If you ran the Command Prompt / PowerShell as Administrator, close it.")
        print("     - Run the script in a standard Command Prompt (non-Administrator).")
        print("     - The script and Microsoft Outlook must run at the same privilege level.")
        input("\nPress any key to exit...")
        return

    # 4. Check MAPI Namespace
    try:
        namespace = outlook.GetNamespace("MAPI")
        print("[OK] Successfully retrieved MAPI namespace.")
    except Exception as e:
        print(f"[FAIL] Could not retrieve MAPI namespace: {e}")
        input("\nPress any key to exit...")
        return

    # 5. Check Default Inbox Folder
    try:
        inbox = namespace.GetDefaultFolder(6)  # olFolderInbox
        print(f"[OK] Successfully accessed default Inbox folder.")
        print(f"Inbox Folder Name: {inbox.Name}")
        print(f"Total items in Inbox: {inbox.Items.Count}")
    except Exception as e:
        print(f"[FAIL] Could not access default Inbox folder: {e}")
        print("\nTroubleshooting:")
        print("  1. Outlook may not have an active email account set up.")
        print("  2. Open Outlook and make sure you can see your Inbox and send/receive emails.")
        input("\nPress any key to exit...")
        return

    # 6. Check Accounts configured
    try:
        print("\nConfigured Accounts in Outlook:")
        for account in namespace.Accounts:
            print(f"  - Email: {account.DisplayName} (SmtpAddress: {account.SmtpAddress})")
    except Exception as e:
        print(f"Could not list accounts: {e}")

    print("\n" + "=" * 60)
    print("[SUCCESS] Outlook COM configuration is fully working on this PC!")
    print("=" * 60)
    input("\nPress any key to exit...")

if __name__ == "__main__":
    main()
