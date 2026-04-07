"""
Sidebar navigation and status component
"""
import streamlit as st
from typing import List, Dict, Any
from config import PAGES
from services import APIClient


def render_sidebar(api_client: APIClient) -> str:
    """
    Render sidebar with navigation and system status
    
    Args:
        api_client: APIClient instance for backend communication
    
    Returns:
        Selected page name
    """
    with st.sidebar:
        st.title("🎯 Navigation")
        
        # Page navigation
        page = st.radio(
            "Select Feature",
            list(PAGES.values()),
            label_visibility="collapsed"
        )
        
        st.divider()
        
        # System Status Section
        st.markdown("### 📡 System Status")
        
        # Check backend health
        try:
            health_data = api_client.check_health()
            if health_data:
                st.success("✅ Backend Connected")
            else:
                st.warning("⚠️ Backend Unreachable")
        except Exception as e:
            st.error("❌ Backend Offline")
            st.caption(f"Error: {str(e)}")
        
        st.divider()
        
        # Available Datasets Section
        st.markdown("### 📂 Available Datasets")
        
        try:
            datasets_response = api_client.get_datasets()
            datasets = datasets_response.get('datasets', [])
            
            if datasets:
                st.metric("Total Datasets", len(datasets))
                
                # Show recent datasets (max 10)
                st.caption("📊 Recent datasets:")
                for dataset in datasets[:10]:
                    name = dataset.get('name', 'Unknown')
                    size_mb = dataset.get('size_mb', 0)
                    st.caption(f"• {name}")
                    st.caption(f"  ↳ {size_mb:.2f} MB", help=f"Size: {size_mb:.2f} MB")
            else:
                st.info("No datasets found")
                
        except Exception as e:
            st.error("Failed to load datasets")
            st.caption(f"Error: {str(e)}")
        
        st.divider()
        st.caption("💡 Upload data to get started")
    
    return page
