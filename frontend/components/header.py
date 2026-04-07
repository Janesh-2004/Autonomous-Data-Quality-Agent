"""
Header component
"""
import streamlit as st


def render_header():
    """Render the main application header"""
    st.markdown("""
    <div class="main-header">
        <h1>📊 Advanced Data Quality & Transformation Platform</h1>
        <p>AI-Powered Data Profiling, Quality Analysis & Transformation</p>
    </div>
    """, unsafe_allow_html=True)
