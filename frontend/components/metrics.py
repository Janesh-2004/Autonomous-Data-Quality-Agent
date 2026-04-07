"""
Metrics card component
"""
import streamlit as st
from typing import Optional


def render_metric_card(title: str, value: str, color: str = "#667eea"):
    """
    Render a styled metric card
    
    Args:
        title: Title of the metric
        value: Value to display
        color: Border color (hex code)
    """
    st.markdown(f"""
    <div class="metric-card" style="border-left-color: {color};">
        <h3>{title}</h3>
        <div class="value">{value}</div>
    </div>
    """, unsafe_allow_html=True)


def render_status_badge(status: str) -> str:
    """
    Get HTML for status badge
    
    Args:
        status: Status text (excellent, good, poor)
    
    Returns:
        HTML string for status badge
    """
    status_lower = status.lower()
    
    if status_lower in ['excellent', 'high', 'good']:
        css_class = 'status-excellent'
    elif status_lower in ['medium', 'moderate', 'fair']:
        css_class = 'status-good'
    else:
        css_class = 'status-poor'
    
    return f'<span class="{css_class}">{status}</span>'
