import os
import zipfile

def main():
    # Get paths relative to this script
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parent_dir = os.path.dirname(script_dir)
    folder_name = os.path.basename(script_dir)
    zip_path = os.path.join(parent_dir, f"{folder_name}.zip")
    
    # In our case, if folder is sales-agent, zip should be sales.zip (per previous zips)
    if folder_name == "sales-agent":
        zip_path = os.path.join(parent_dir, "sales.zip")
        
    print(f"[Ragnarok] Auto-building archive: {zip_path}")
    
    exclude_dirs = {"venv", "logs", "__pycache__", ".git"}
    exclude_files = {".env", "sales.zip", "sales_agent.zip", "E_Service.zip", ".DS_Store"}
    
    try:
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for root, dirs, files in os.walk(script_dir):
                # Avoid traversing into excluded directories
                dirs[:] = [d for d in dirs if d not in exclude_dirs]
                
                for file in files:
                    if file in exclude_files or file.endswith(".zip"):
                        continue
                    file_path = os.path.join(root, file)
                    rel_path = os.path.relpath(file_path, parent_dir)
                    zipf.write(file_path, rel_path)
        print(f"[Ragnarok] Archive {os.path.basename(zip_path)} built successfully.")
    except Exception as e:
        print(f"[ERROR] Failed to build zip archive: {e}")

if __name__ == "__main__":
    main()
