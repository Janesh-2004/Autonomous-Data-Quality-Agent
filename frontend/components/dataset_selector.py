"""
Dataset selector component
"""
import streamlit as st
from typing import List, Dict, Any, Optional


def render_dataset_selector(
    datasets: List[Dict[str, Any]],
    filter_transformations: bool = True,
    label: str = "Choose dataset:",
    help_text: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Render dataset selection dropdown
    
    Args:
        datasets: List of dataset dictionaries
        filter_transformations: Whether to filter out transformation results
        label: Label for the selectbox
        help_text: Optional help text
    
    Returns:
        Selected dataset dictionary or None
    """
    if not datasets:
        st.warning("⚠️ No datasets available. Please upload a dataset first.")
        return None
    
    # Filter datasets if needed
    if filter_transformations:
        filtered_datasets = [
            d for d in datasets 
            if 'transform' not in d.get('name', '').lower() 
            and d.get('source') == 'uploads'
        ]
    else:
        filtered_datasets = datasets
    
    if not filtered_datasets:
        st.warning("⚠️ No datasets match the filter criteria.")
        return None
    
    st.markdown("### 📁 Select Dataset")
    
    # Sort datasets by upload_date (newest first)
    filtered_datasets_sorted = sorted(
        filtered_datasets,
        key=lambda x: x.get('upload_date', ''),
        reverse=True
    )
    
    # Create selection options with badges and file type labels
    dataset_options = []
    for idx, dataset in enumerate(filtered_datasets_sorted):
        name = dataset.get('name')
        file_type = dataset.get('type', '')
        
        # Determine file type icon
        if file_type == 'sqlite_db':
            type_icon = "🗄️ Database"
        elif file_type in ['csv', 'text/csv']:
            type_icon = "📊 CSV"
        elif file_type in ['xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet']:
            type_icon = "📗 Excel"
        else:
            type_icon = "📄 File"
        
        # Add NEW badge ONLY for the first file (newest)
        if idx == 0 and len(filtered_datasets_sorted) > 1:
            label = f"{type_icon} | 🆕 NEW | {name}"
        else:
            label = f"{type_icon} | {name}"
        
        dataset_options.append((label, name, dataset))
    
    selected_display = st.selectbox(
        label,
        options=[opt[0] for opt in dataset_options],
        help=help_text if help_text else "Select a dataset (🆕 NEW = most recent)"
    )
    
    # Extract selected dataset from formatted display
    selected_dataset = next(opt[2] for opt in dataset_options if opt[0] == selected_display)
    selected_name = selected_dataset.get('name')
    
    if selected_name:
        
        # Get file type label
        file_type = selected_dataset.get('type', 'Unknown')
        if file_type == 'sqlite_db':
            type_label = "🗄️ Database"
        elif file_type in ['csv', 'text/csv']:
            type_label = "📊 CSV"
        elif file_type in ['xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet']:
            type_label = "📗 Excel"
        else:
            type_label = f"📄 {file_type}"
        
        # Show dataset info
        st.markdown(f"""
        <div style="display: grid; grid-template-columns: 1fr 1fr 1fr 1fr; gap: 1rem; margin-bottom: 1rem;">
            <div style="padding: 1rem; background: #f8f9fa; border-radius: 8px;">
                <div style="font-size: 0.85rem; color: #667eea; font-weight: 600;">📦 Dataset</div>
                <div class="file-details" style="margin-top: 0.3rem; word-break: break-word;">{selected_name}</div>
            </div>
            <div style="padding: 1rem; background: #f8f9fa; border-radius: 8px;">
                <div style="font-size: 0.85rem; color: #667eea; font-weight: 600;">📋 Type</div>
                <div class="file-details" style="margin-top: 0.3rem;">{type_label}</div>
            </div>
            <div style="padding: 1rem; background: #f8f9fa; border-radius: 8px;">
                <div style="font-size: 0.85rem; color: #667eea; font-weight: 600;">📅 Uploaded</div>
                <div class="file-details" style="margin-top: 0.3rem;">{selected_dataset.get('upload_date', 'N/A')}</div>
            </div>
            <div style="padding: 1rem; background: #f8f9fa; border-radius: 8px;">
                <div style="font-size: 0.85rem; color: #667eea; font-weight: 600;">💾 Size</div>
                <div class="file-details" style="margin-top: 0.3rem;">{selected_dataset.get('size_mb', 0):.2f} MB</div>
            </div>
        </div>
        """, unsafe_allow_html=True)
        
        return selected_dataset
    
    return None
