"""
Test script to verify all frontend modules can be imported
"""
import sys
from pathlib import Path


FRONTEND_DIR = Path(__file__).resolve().parent
if str(FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(FRONTEND_DIR))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

def test_imports():
    """Test all module imports"""
    errors = []
    
    # Test config
    try:
        from config import BACKEND_URL, PAGES, CSS_STYLES
        print("✅ config.py imports successfully")
        print(f"   - BACKEND_URL: {BACKEND_URL}")
        print(f"   - Pages: {list(PAGES.keys())}")
    except Exception as e:
        errors.append(f"❌ config.py failed: {e}")
    
    # Test services
    try:
        from services import APIClient
        client = APIClient()
        print("✅ services/api_client.py imports successfully")
        print(f"   - API Client initialized")
    except Exception as e:
        errors.append(f"❌ services/api_client.py failed: {e}")
    
    # Test components
    try:
        from components import (
            render_header,
            render_sidebar,
            render_dataset_selector,
            render_metric_card
        )
        print("✅ components/ imports successfully")
        print(f"   - 4 components loaded")
    except Exception as e:
        errors.append(f"❌ components/ failed: {e}")
    
    # Test pages
    try:
        from pages_modules import (
            render_upload_page,
            render_reports_page,
            render_ai_analysis_page,
            render_adqa_page,
            render_transform_page,
            render_compare_page
        )
        print("✅ pages/ imports successfully")
        print(f"   - 6 pages loaded")
    except Exception as e:
        errors.append(f"❌ pages/ failed: {e}")
    
    # Test main app
    try:
        import streamlit_app_new
        print("✅ streamlit_app.py imports successfully")
    except Exception as e:
        errors.append(f"❌ streamlit_app.py failed: {e}")
    
    # Print summary
    print("\n" + "="*50)
    if errors:
        print("❌ IMPORT TESTS FAILED")
        for error in errors:
            print(error)
        return False
    else:
        print("✅ ALL IMPORT TESTS PASSED!")
        print("\nFrontend refactoring successful!")
        print("Ready to run: streamlit run frontend/streamlit_app_new.py")
        return True

if __name__ == "__main__":
    success = test_imports()
    sys.exit(0 if success else 1)
