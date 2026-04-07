"""
Main Streamlit Application - Modular Entry Point
Advanced Data Quality & Transformation Platform
"""
import streamlit as st

# Import configuration
from config import (
    PAGE_TITLE,
    PAGE_ICON,
    LAYOUT,
    INITIAL_SIDEBAR_STATE,
    CSS_STYLES,
    PAGES
)

# Import services
from services import APIClient

# Import components
from components import (
    render_header,
    render_sidebar
)

# Import pages
from pages_modules import (
    render_upload_page,
    render_reports_page,
    render_ai_analysis_page,
    render_adqa_page,
    render_transform_page,
    render_compare_page,
    render_relational_page  # NEW
)


# ==================== APP CONFIGURATION ====================
st.set_page_config(
    page_title=PAGE_TITLE,
    page_icon=PAGE_ICON,
    layout=LAYOUT,
    initial_sidebar_state=INITIAL_SIDEBAR_STATE
)

# Apply custom CSS
st.markdown(CSS_STYLES, unsafe_allow_html=True)

# Initialize API client
api_client = APIClient()


# ==================== MAIN APP ====================
def main():
    """Main application entry point"""
    
    # Render header
    render_header()
    
    # Render sidebar and get selected page
    selected_page = render_sidebar(api_client)
    
    # Route to the appropriate page based on selection
    if selected_page == PAGES["UPLOAD"]:
        render_upload_page(api_client)
    
    elif selected_page == PAGES["REPORTS"]:
        render_reports_page(api_client)
    
    elif selected_page == PAGES["AI_ANALYSIS"]:
        render_ai_analysis_page(api_client)
    
    elif selected_page == PAGES["ADQA"]:
        render_adqa_page(api_client)
    
    elif selected_page == PAGES["TRANSFORM"]:
        render_transform_page(api_client)
    
    elif selected_page == PAGES["COMPARE"]:
        render_compare_page(api_client)
    
    elif selected_page == PAGES["RELATIONAL"]:  # NEW: Multi-table features
        render_relational_page(api_client)
    
    else:
        st.error(f"❌ Unknown page: {selected_page}")


# ==================== RUN APP ====================
if __name__ == "__main__":
    main()
