"""
Compare Results Page - Compare Original vs Transformed Datasets
Full-featured comparison interface with detailed analytics, visualizations, and file management.
"""
import streamlit as st
import pandas as pd
import requests
from pathlib import Path
from services import APIClient
from collections import defaultdict
from utils.file_helpers import format_file_list, extract_filename_from_option
import re

# Get API URL
BACKEND_URL = "http://localhost:8000"


def format_display_value(val, decimals=2, column_name=''):
    """
    Smart formatting for data quality comparison displays.
    Industry best practice: context-aware precision.
    
    Rules:
    - Phone numbers: No commas (9999900001, not 9,999,900,001)
    - Integers: No decimals (42, not 42.00)
    - Small numbers (<1): 3 decimals (0.124)
    - Large numbers: Comma separators (1,234.56)
    - Default: 2 decimals (23.12)
    """
    if pd.isna(val) or val is None:
        return '(empty)'
    
    # Handle string 'nan' explicitly
    if isinstance(val, str) and val.lower() == 'nan':
        return '(empty)'
    
    try:
        num_val = float(val)
        
        # Integer detection (exact or very close)
        if abs(num_val - round(num_val)) < 0.0001:
            int_val = int(round(num_val))
            
            # PHONE NUMBER DETECTION: No commas for phone-like columns or 10-digit numbers
            col_lower = column_name.lower()
            is_phone_column = 'phone' in col_lower or 'mobile' in col_lower or 'tel' in col_lower
            is_10_digit = len(str(int_val)) == 10
            
            if is_phone_column or is_10_digit:
                return str(int_val)  # No commas for phone numbers
            
            return f"{int_val:,}"  # Commas for other integers
        
        # Small number precision (between 0 and 1)
        if 0 < abs(num_val) < 1:
            return f"{num_val:.3f}"
        
        # Default: 2 decimals with comma separator for thousands
        return f"{num_val:,.{decimals}f}"
    
    except (ValueError, TypeError):
        # Not a number, return as string
        return str(val)


def compare_datasets(original_df, transformed_df):
    """
    Compare original and transformed dataframes to identify changed rows and cells.
    Returns rows with changes and their comparison status.
    
    Changes include:
    - Modified cell values
    - New columns added (entire row considered changed)
    - Rows where any cell changed
    """
    # Ensure same row count for comparison
    min_rows = min(len(original_df), len(transformed_df))
    original_subset = original_df.iloc[:min_rows].reset_index(drop=True)
    transformed_subset = transformed_df.iloc[:min_rows].reset_index(drop=True)
    
    # Get common columns and new columns
    common_cols = list(set(original_subset.columns) & set(transformed_subset.columns))
    new_cols = list(set(transformed_subset.columns) - set(original_subset.columns))
    
    # Find rows with changes
    changed_rows_indices = []
    
    for idx in range(len(original_subset)):
        row_changed = False
        
        # Check if new columns were added (consider this a change)
        if new_cols:
            row_changed = True
        
        # Check common columns for changes
        if not row_changed:
            for col in common_cols:
                orig_val = original_subset.loc[idx, col]
                trans_val = transformed_subset.loc[idx, col]
                
                # Compare values
                if pd.isna(orig_val) and pd.isna(trans_val):
                    continue  # Both are NaN, no change
                elif pd.isna(orig_val) or pd.isna(trans_val):
                    row_changed = True
                    break
                elif str(orig_val) != str(trans_val):
                    row_changed = True
                    break
        
        if row_changed:
            changed_rows_indices.append(idx)
    
    return changed_rows_indices, common_cols, original_subset, transformed_subset


def get_column_comparison_table(original_df, transformed_df):
    """
    Generate detailed column-by-column comparison with change indicators.
    """
    all_columns = sorted(set(list(original_df.columns) + list(transformed_df.columns)))
    comparison_data = []
    
    for col in all_columns:
        row = {"Column": col}
        
        # Original column stats
        if col in original_df.columns:
            orig_missing = original_df[col].isna().sum()
            orig_missing_pct = (orig_missing / len(original_df)) * 100 if len(original_df) > 0 else 0
            orig_dtype = str(original_df[col].dtype)
            orig_unique = original_df[col].nunique()
            
            if orig_missing == 0:
                row["Original Missing"] = "✅ None (0%)"
            else:
                row["Original Missing"] = f"{orig_missing} ({orig_missing_pct:.1f}%)"
            
            row["Original Type"] = orig_dtype
            row["Original Unique"] = orig_unique
        else:
            row["Original Missing"] = "N/A"
            row["Original Type"] = "N/A"
            row["Original Unique"] = "N/A"
        
        # Transformed column stats
        if col in transformed_df.columns:
            trans_missing = transformed_df[col].isna().sum()
            trans_missing_pct = (trans_missing / len(transformed_df)) * 100 if len(transformed_df) > 0 else 0
            trans_dtype = str(transformed_df[col].dtype)
            trans_unique = transformed_df[col].nunique()
            
            if trans_missing == 0:
                row["Transformed Missing"] = "✅ None (0%)"
            else:
                row["Transformed Missing"] = f"{trans_missing} ({trans_missing_pct:.1f}%)"
            
            row["Transformed Type"] = trans_dtype
            row["Transformed Unique"] = trans_unique
        else:
            row["Transformed Missing"] = "N/A"
            row["Transformed Type"] = "N/A"
            row["Transformed Unique"] = "N/A"
        
        # Determine status and color
        if col not in original_df.columns:
            row["Status"] = "🆕 NEW"
            row["Color"] = "red"
        elif col not in transformed_df.columns:
            row["Status"] = "❌ DROPPED"
            row["Color"] = "red"
        else:
            # Check if column was modified
            orig_missing = original_df[col].isna().sum()
            trans_missing = transformed_df[col].isna().sum()
            orig_dtype = str(original_df[col].dtype)
            trans_dtype = str(transformed_df[col].dtype)
            
            changes = []
            if orig_missing != trans_missing:
                changes.append(f"Missing changed: {orig_missing} → {trans_missing}")
            if orig_dtype != trans_dtype:
                changes.append(f"Type: {orig_dtype} → {trans_dtype}")
            
            if changes:
                row["Status"] = "⚠️ MODIFIED"
                row["Color"] = "red"
            else:
                row["Status"] = "✅ UNCHANGED"
                row["Color"] = "green"
        
        comparison_data.append(row)
    
    return pd.DataFrame(comparison_data)


def count_outliers(series):
    """Count outliers using IQR method for numeric columns"""
    if series.dtype in ['float64', 'int64', 'int32', 'float32']:
        Q1 = series.quantile(0.25)
        Q3 = series.quantile(0.75)
        IQR = Q3 - Q1
        lower_bound = Q1 - 1.5 * IQR
        upper_bound = Q3 + 1.5 * IQR
        outliers = ((series < lower_bound) | (series > upper_bound)).sum()
        return int(outliers)
    return 0


def render_download_button(file_path, file_ext, button_label="📥 Download Transformed File"):
    """
    Render a download button for the transformed file.
    Supports CSV, Excel (.xlsx), and Database (.db, .sqlite) files.
    """
    import os
    
    try:
        if not os.path.exists(file_path):
            st.warning(f"⚠️ Transformed file not found: {file_path}")
            return
        
        # Read file content
        with open(file_path, 'rb') as f:
            file_bytes = f.read()
        
        # Determine MIME type
        if file_ext == '.csv':
            mime_type = 'text/csv'
        elif file_ext == '.xlsx':
            mime_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        elif file_ext in ['.db', '.sqlite']:
            mime_type = 'application/x-sqlite3'
        else:
            mime_type = 'application/octet-stream'
        
        # Get file name
        file_name = os.path.basename(file_path)
        
        # Get file size
        file_size_mb = len(file_bytes) / (1024 * 1024)
        
        st.divider()
        st.markdown("### 💾 Download Transformed Dataset")
        
        col1, col2, col3 = st.columns([2, 1, 1])
        with col1:
            st.info(f"**File:** {file_name}")
        with col2:
            st.info(f"**Size:** {file_size_mb:.2f} MB")
        with col3:
            st.info(f"**Type:** {file_ext.upper()[1:]}")
        
        # Download button
        st.download_button(
            label=button_label,
            data=file_bytes,
            file_name=file_name,
            mime=mime_type,
            use_container_width=True,
            type="primary"
        )
        
        st.success("✅ Click the button above to download your transformed dataset!")
        
    except Exception as e:
        st.error(f"❌ Error preparing download: {str(e)}")


def render_compare_page(api_client: APIClient):
    """Render the comprehensive data comparison page"""
    
    # ============== PAGE HEADER ==============
    st.markdown("## 📈 Compare Results")
    st.markdown("""
    <div class="info-box">
        📊 Compare your original dataset with the transformed version to see data quality improvements.
    </div>
    """, unsafe_allow_html=True)
    
    # ============== GET AVAILABLE DATASETS ==============
    try:
        resp = requests.get(f"{BACKEND_URL}/datasets", timeout=5)
        if resp.status_code == 200:
            all_datasets = resp.json().get('datasets', [])
            
            # Separate datasets by source and type, and filter out Excel temp/lock files (filenames starting with '~$')
            def is_valid_file(d):
                fname = d.get('filename', '')
                return not fname.startswith('~$')

            original_datasets = [d for d in all_datasets if d.get('source') == 'uploads' and is_valid_file(d)]

            # Transformed datasets: those from 'transformations' folder
            # This includes both _transformed_all_* (batch) and _working (individual chained)
            transformed_datasets = [d for d in all_datasets if d.get('source') == 'transformations' and is_valid_file(d)]

            # If no datasets found by source, fallback to name-based filtering
            if not original_datasets:
                original_datasets = [d for d in all_datasets if '_transformed' not in d.get('name', '') and is_valid_file(d)]
            if not transformed_datasets:
                transformed_datasets = [d for d in all_datasets if ('_transformed' in d.get('name', '') or '_working' in d.get('name', '')) and is_valid_file(d)]
        else:
            all_datasets = []
            original_datasets = []
            transformed_datasets = []
    except Exception as e:
        st.error(f"❌ Error loading datasets: {str(e)}")
        st.stop()
    
    if not original_datasets and not transformed_datasets:
        st.warning("⚠️ No datasets found. Upload and transform data first.")
        st.stop()
    
    # ============== DATASET SELECTION ==============
    st.markdown("### 🔍 Select Datasets to Compare")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("**📁 Original Dataset**")
        if original_datasets:
            original_datasets_sorted = sorted(
                original_datasets, 
                key=lambda x: x.get('upload_date', ''), 
                reverse=True
            )
            original_options = []
            for idx, d in enumerate(original_datasets_sorted):
                ext = Path(d['filename']).suffix.lower()
                if ext == '.csv':
                    type_icon = '📊 CSV'
                elif ext in ['.db', '.sqlite']:
                    type_icon = '🗄️ DB'
                elif ext == '.xlsx':
                    type_icon = '📗 Excel'
                else:
                    type_icon = f'📄 {ext.upper()[1:]}' if ext else '📄 File'
                if idx == 0 and len(original_datasets_sorted) > 1:
                    label = f"{type_icon} | 🆕 NEW | {d['filename']} ({d.get('size_mb', '?')} MB)"
                else:
                    label = f"{type_icon} | {d['filename']} ({d.get('size_mb', '?')} MB)"
                original_options.append((label, d['name']))
            selected_original_display = st.selectbox(
                "Original Dataset",
                options=[opt[0] for opt in original_options],
                help="Select the original dataset",
                label_visibility="collapsed"
            )
            original_table = next(opt[1] for opt in original_options if opt[0] == selected_original_display)
        else:
            st.warning("❌ No original datasets found")
            st.stop()
    
    with col2:
        st.markdown("**✨ Transformed Dataset**")
        if transformed_datasets:
            transformed_datasets_sorted = sorted(
                transformed_datasets,
                key=lambda x: x.get('upload_date', ''),
                reverse=True
            )
            transformed_options = []
            for idx, d in enumerate(transformed_datasets_sorted):
                ext = Path(d['filename']).suffix.lower()
                if ext == '.csv':
                    type_icon = '📊 CSV'
                elif ext == '.xlsx':
                    type_icon = '📗 Excel'
                elif ext in ['.db', '.sqlite']:
                    type_icon = '🗄️ DB'
                else:
                    type_icon = f'📄 {ext.upper()[1:]}' if ext else '📄 File'
                if idx == 0 and len(transformed_datasets_sorted) > 1:
                    label = f"{type_icon} | 🆕 NEW | {d['filename']} ({d.get('size_mb', '?')} MB)"
                else:
                    label = f"{type_icon} | {d['filename']} ({d.get('size_mb', '?')} MB)"
                transformed_options.append((label, d['name']))
            selected_transformed_display = st.selectbox(
                "Transformed Dataset",
                options=[opt[0] for opt in transformed_options],
                help="Select the transformed dataset (🆕 NEW = most recent)",
                label_visibility="collapsed",
                index=0
            )
            transformed_table = next(opt[1] for opt in transformed_options if opt[0] == selected_transformed_display)
        else:
            st.warning("⚠️ No transformed datasets found")
            st.stop()
    
    st.divider()
    
    # ============== GENERATE COMPARISON ==============
    if st.button("📊 Generate Comparison Report", use_container_width=True, type="primary"):
        with st.spinner("Analyzing data quality and generating detailed comparison..."):
            try:
                # Look up actual filenames for selected dataset names
                orig_file_rec = next((d for d in original_datasets if d['name'] == original_table), None)
                trans_file_rec = next((d for d in transformed_datasets if d['name'] == transformed_table), None)
                orig_filename = orig_file_rec['filename'] if orig_file_rec else ''
                trans_filename = trans_file_rec['filename'] if trans_file_rec else ''
                orig_ext = Path(orig_filename).suffix.lower()
                trans_ext = Path(trans_filename).suffix.lower()
                st.info(f"[DEBUG] Detected file extensions: Original = '{orig_ext}', Transformed = '{trans_ext}' (from filenames: '{orig_filename}', '{trans_filename}')")
                # Helper to render a single comparison (no expander)
                def render_comparison_content(original_df, transformed_df):
                    # ...existing code for metrics, column comparison, changed rows, charts, summary...
                    orig_rows = len(original_df)
                    trans_rows = len(transformed_df)
                    orig_cols = len(original_df.columns)
                    trans_cols = len(transformed_df.columns)
                    orig_missing = (original_df.isna().sum().sum() / (orig_rows * orig_cols) * 100) if orig_rows and orig_cols else 0
                    trans_missing = (transformed_df.isna().sum().sum() / (trans_rows * trans_cols) * 100) if trans_rows and trans_cols else 0
                    st.markdown("---")
                    st.markdown("### 📊 Overall Data Quality Metrics")
                    metric_cols = st.columns(4)
                    with metric_cols[0]:
                        st.metric("Total Rows", f"{trans_rows:,}", f"{trans_rows - orig_rows:+,}")
                    with metric_cols[1]:
                        st.metric("Total Columns", f"{trans_cols}", f"{trans_cols - orig_cols:+}")
                    with metric_cols[2]:
                        missing_improvement = orig_missing - trans_missing
                        st.metric("Missing Data %", f"{trans_missing:.2f}%", f"{-missing_improvement:.2f}%", delta_color="inverse")
                    with metric_cols[3]:
                        completeness_score = max(0, 100 - trans_missing)
                        dtype_score = 100
                        consistency_score = 100
                        quality_score = (completeness_score * 0.6 + dtype_score * 0.2 + consistency_score * 0.2)
                        orig_completeness = max(0, 100 - orig_missing)
                        quality_improvement = quality_score - orig_completeness
                        st.metric("Quality Score", f"{quality_score:.1f}%", f"{quality_improvement:+.1f}%")
                    st.divider()
                    st.markdown("### 📊 Column-by-Column Detailed Comparison")
                    st.markdown("**Legend:** 🟢 Green = No changes | 🔴 Red = Changes detected")
                    comparison_df = get_column_comparison_table(original_df, transformed_df)
                    styled_df = comparison_df.drop("Color", axis=1).style.apply(
                        lambda row: ["background-color: #ffcccc"] * len(row) if comparison_df.loc[row.name, "Color"] == "red" 
                        else ["background-color: #ccffcc"] * len(row),
                        axis=1
                    )
                    st.dataframe(styled_df, use_container_width=True, height=400)
                    st.divider()
                    st.markdown("### 🔍 Data Preview - Changed Rows")
                    changed_rows_indices, common_cols, original_subset, transformed_subset = compare_datasets(original_df, transformed_df)
                    
                    # Identify new and dropped columns
                    new_cols = list(set(transformed_subset.columns) - set(original_subset.columns))
                    dropped_cols = list(set(original_subset.columns) - set(transformed_subset.columns))
                    
                    if len(changed_rows_indices) == 0:
                        st.success("✅ No data changes detected! All rows are identical.")
                    else:
                        st.info(f"Found {len(changed_rows_indices)} rows with changes (showing top 10)")
                        if new_cols:
                            st.success(f"🆕 New columns added: {', '.join(new_cols)}")
                        if dropped_cols:
                            st.warning(f"🗑️ Columns removed: {', '.join(dropped_cols)}")
                        st.markdown("""
                        <style>
                            .scroll-container {overflow-x: auto; max-height: 600px; border: 1px solid #ddd; border-radius: 5px; padding: 10px; margin-bottom: 20px;}
                            .data-table {width: 100%; border-collapse: collapse; font-size: 13px; background-color: white;}
                            .data-table th {position: sticky; top: 0; padding: 12px; text-align: left; background-color: #667eea; color: white; font-weight: 600; z-index: 10;}
                            .original-header {background-color: #ff6b6b; color: white !important;}
                            .transformed-header {background-color: #51cf66; color: white !important;}
                            .new-column-header {background-color: #ffa500; color: white !important;}
                            .data-table td {border: 1px solid #ddd; padding: 12px; background-color: white;}
                            .changed-cell {background-color: #ffcccc !important; color: #333333 !important; font-weight: 500;}
                            .changed-green {background-color: #ccffcc !important; color: #333333 !important; font-weight: 500;}
                            .new-column-cell {background-color: #ffe5cc !important; color: #333333 !important; font-weight: 500;}
                            .unchanged-cell {background-color: #ffffff !important; color: #333333 !important;}
                        </style>
                        """, unsafe_allow_html=True)
                        top_changed = changed_rows_indices[:10]
                        col_left, col_right = st.columns(2)
                        with col_left:
                            st.markdown("**📋 Original Dataset**")
                            original_display = original_subset.iloc[top_changed].copy()
                            original_display.insert(0, 'S.No', range(1, len(original_display) + 1))
                            table_html = "<div class='scroll-container'><table class='data-table'><thead><tr>"
                            for col in original_display.columns:
                                table_html += f"<th class='original-header'>{col}</th>"
                            table_html += "</tr></thead><tbody>"
                            for idx, row in original_display.iterrows():
                                table_html += "<tr>"
                                for col_name, val in zip(original_display.columns, row):
                                    # Apply smart formatting for numeric values (pass column name for phone detection)
                                    val_str = format_display_value(val, column_name=col_name) if col_name != 'S.No' else str(int(val))
                                    if col_name in transformed_subset.columns and col_name != 'S.No':
                                        trans_val = transformed_subset.loc[idx, col_name]
                                        trans_str = format_display_value(trans_val, column_name=col_name)
                                        is_changed = val_str != trans_str
                                    else:
                                        is_changed = False
                                    cell_class = 'changed-cell' if is_changed else ''
                                    table_html += f"<td class='{cell_class}'>{val_str}</td>"
                                table_html += "</tr>"
                            table_html += "</tbody></table></div>"
                            st.markdown(table_html, unsafe_allow_html=True)
                        with col_right:
                            st.markdown("**✅ Transformed Dataset**")
                            transformed_display = transformed_subset.iloc[top_changed].copy()
                            transformed_display.insert(0, 'S.No', range(1, len(transformed_display) + 1))
                            table_html = "<div class='scroll-container'><table class='data-table'><thead><tr>"
                            for col in transformed_display.columns:
                                # Mark new columns with special header
                                header_class = 'new-column-header' if col in new_cols else 'transformed-header'
                                col_label = f"{col} 🆕" if col in new_cols else col
                                table_html += f"<th class='{header_class}'>{col_label}</th>"
                            table_html += "</tr></thead><tbody>"
                            for idx, row in transformed_display.iterrows():
                                table_html += "<tr>"
                                for col_name, val in zip(transformed_display.columns, row):
                                    # Apply smart formatting for numeric values (pass column name for phone detection)
                                    val_str = format_display_value(val, column_name=col_name) if col_name != 'S.No' else str(int(val))
                                    
                                    # Check if this is a new column
                                    if col_name in new_cols:
                                        cell_class = 'new-column-cell'
                                    elif col_name in original_subset.columns and col_name != 'S.No':
                                        orig_val = original_subset.loc[idx, col_name]
                                        orig_str = format_display_value(orig_val, column_name=col_name)
                                        is_changed = val_str != orig_str
                                        cell_class = 'changed-green' if is_changed else ''
                                    else:
                                        cell_class = ''
                                    
                                    table_html += f"<td class='{cell_class}'>{val_str}</td>"
                                table_html += "</tr>"
                            table_html += "</tbody></table></div>"
                            st.markdown(table_html, unsafe_allow_html=True)
                    st.divider()
                    st.markdown("### 📈 Visual Comparison Charts")
                    chart_col1, chart_col2 = st.columns(2)
                    with chart_col1:
                        st.markdown("**Missing Values Before vs After**")
                        missing_data = []
                        for col in common_cols:
                            if col in original_df.columns and col in transformed_df.columns:
                                orig_pct = (original_df[col].isna().sum() / len(original_df)) * 100 if len(original_df) > 0 else 0
                                trans_pct = (transformed_df[col].isna().sum() / len(transformed_df)) * 100 if len(transformed_df) > 0 else 0
                                missing_data.append({"Column": col[:15], "Original": orig_pct, "Transformed": trans_pct})
                        if missing_data:
                            st.bar_chart(pd.DataFrame(missing_data).set_index("Column"))
                        else:
                            st.info("No common columns")
                    with chart_col2:
                        st.markdown("**Column Status Distribution**")
                        status_counts = comparison_df["Status"].str.extract(r"(NEW|DROPPED|MODIFIED|UNCHANGED)")[0].value_counts()
                        status_df = status_counts.reset_index()
                        status_df.columns = ['Status', 'Count']
                        st.bar_chart(status_df.set_index('Status'))
                    st.divider()
                    st.markdown("### 📊 Advanced Data Quality Visualizations")
                    viz_col3, viz_col4 = st.columns(2)
                    with viz_col3:
                        st.markdown("**Outlier Distribution**")
                        outlier_comparison = []
                        for col in common_cols:
                            if col in original_df.columns and col in transformed_df.columns:
                                if original_df[col].dtype in ['float64', 'int64', 'int32', 'float32'] or \
                                   transformed_df[col].dtype in ['float64', 'int64', 'int32', 'float32']:
                                    orig_outliers = count_outliers(original_df[col].dropna())
                                    trans_outliers = count_outliers(transformed_df[col].dropna())
                                    if orig_outliers > 0 or trans_outliers > 0:
                                        outlier_comparison.append({
                                            "Column": col[:15],
                                            "Original": orig_outliers,
                                            "Transformed": trans_outliers
                                        })
                        if outlier_comparison:
                            outlier_df = pd.DataFrame(outlier_comparison)
                            st.bar_chart(outlier_df.set_index("Column"))
                        else:
                            st.info("✅ No outliers detected in numeric columns")
                    with viz_col4:
                        st.markdown("**Unique Values Comparison**")
                        unique_comparison = []
                        for col in common_cols:
                            if col in original_df.columns and col in transformed_df.columns:
                                orig_unique = original_df[col].nunique()
                                trans_unique = transformed_df[col].nunique()
                                unique_comparison.append({
                                    "Column": col[:15],
                                    "Original": orig_unique,
                                    "Transformed": trans_unique
                                })
                        if unique_comparison:
                            unique_df = pd.DataFrame(unique_comparison)
                            unique_df["Change"] = abs(unique_df["Original"] - unique_df["Transformed"])
                            unique_df_sorted = unique_df.nlargest(10, "Change")[["Column", "Original", "Transformed"]]
                            if len(unique_df_sorted) > 0:
                                st.bar_chart(unique_df_sorted.set_index("Column"))
                            else:
                                st.info("No significant changes in unique value counts")
                        else:
                            st.info("No common columns to compare")
                    st.divider()
                    st.markdown("### 📝 Comparison Summary")
                    col_s1, col_s2, col_s3 = st.columns(3)
                    with col_s1:
                        st.metric("Total Rows", len(original_df))
                    with col_s2:
                        changed_rows_indices, _, _, _ = compare_datasets(original_df, transformed_df)
                        st.metric("Changed Rows", len(changed_rows_indices))
                    with col_s3:
                        pct = (len(changed_rows_indices) / len(original_df) * 100) if len(original_df) > 0 else 0
                        st.metric("% Changed", f"{pct:.1f}%")
                    st.success("✅ Comparison report generated successfully!")

                # DB vs Excel: retrieve table names from DB using sqlite3, sheet names from Excel using pandas, compare locally
                if orig_ext in ['.db', '.sqlite'] and trans_ext == '.xlsx':
                    import sqlite3
                    import os
                    # Find workspace root (parent of 'frontend')
                    frontend_dir = os.path.dirname(os.path.abspath(__file__))
                    workspace_root = os.path.dirname(os.path.dirname(frontend_dir))
                    db_path = orig_filename
                    excel_path = trans_filename
                    # If not absolute, join with correct workspace-level subfolders
                    if not os.path.isabs(db_path):
                        db_path = os.path.abspath(os.path.join(workspace_root, 'data', 'uploads', orig_filename))
                    if not os.path.isabs(excel_path):
                        excel_path = os.path.abspath(os.path.join(workspace_root, 'data', 'transformations', trans_filename))
                    # Get table names from DB
                    try:
                        conn = sqlite3.connect(db_path)
                        cursor = conn.cursor()
                        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
                        db_tables = [row[0] for row in cursor.fetchall()]
                        conn.close()
                    except Exception as e:
                        st.error(f"❌ Error reading tables from DB: {e}\nPath tried: {db_path}")
                        return
                    # Get sheet names from Excel
                    try:
                        excel_sheets = pd.ExcelFile(excel_path).sheet_names
                    except Exception as e:
                        st.error(f"❌ Error reading sheets from Excel: {e}\nPath tried: {excel_path}")
                        return
                    if not db_tables:
                        st.warning("No tables found in the database.")
                        return
                    for table in db_tables:
                        if table in excel_sheets:
                            # Load data from DB table
                            try:
                                conn = sqlite3.connect(db_path)
                                db_df = pd.read_sql_query(f'SELECT * FROM "{table}"', conn)
                                conn.close()
                            except Exception as e:
                                st.error(f"❌ Error loading data from DB table '{table}': {e}")
                                continue
                            # Load data from Excel sheet
                            try:
                                excel_df = pd.read_excel(excel_path, sheet_name=table)
                            except Exception as e:
                                st.error(f"❌ Error loading data from Excel sheet '{table}': {e}")
                                continue
                            if db_df.empty or excel_df.empty:
                                st.warning(f"Table/Sheet `{table}` is empty in one or both files.")
                                continue
                            with st.expander(f"Table: {table}", expanded=False):
                                render_comparison_content(db_df, excel_df)
                        else:
                            st.warning(f"No matching sheet found for table `{table}` in Excel file.")
                    st.success("✅ All table/sheet comparisons complete.")
                    
                    # Add download button for transformed Excel file
                    render_download_button(excel_path, '.xlsx')
                    
                    return
                
                # Excel vs Excel: treat as single table (single sheet), load locally - MUST BE BEFORE FALLBACK
                if orig_ext in ['.xlsx', '.xls'] and trans_ext in ['.xlsx', '.xls']:
                    import os
                    frontend_dir = os.path.dirname(os.path.abspath(__file__))
                    workspace_root = os.path.dirname(os.path.dirname(frontend_dir))
                    orig_path = orig_filename
                    trans_path = trans_filename
                    # If not absolute, join with correct workspace-level subfolders
                    if not os.path.isabs(orig_path):
                        orig_path = os.path.abspath(os.path.join(workspace_root, 'data', 'uploads', orig_filename))
                    if not os.path.isabs(trans_path):
                        trans_path = os.path.abspath(os.path.join(workspace_root, 'data', 'transformations', trans_filename))
                    try:
                        # Read first sheet from original Excel file
                        orig_df = pd.read_excel(orig_path, sheet_name=0)
                    except Exception as e:
                        st.error(f"❌ Error loading original Excel: {e}\nPath tried: {orig_path}")
                        return
                    try:
                        # Read first sheet from transformed Excel file
                        trans_df = pd.read_excel(trans_path, sheet_name=0)
                    except Exception as e:
                        st.error(f"❌ Error loading transformed Excel: {e}\nPath tried: {trans_path}")
                        return
                    if orig_df.empty or trans_df.empty:
                        st.error("❌ One or both datasets are empty!")
                        return
                    with st.expander(f"Excel File: {Path(original_table).name}", expanded=False):
                        render_comparison_content(orig_df, trans_df)
                    st.success("✅ Excel comparison complete.")
                    
                    # Add download button for transformed Excel file
                    render_download_button(trans_path, '.xlsx')
                    
                    return
                
                # DB vs DB only: fallback to API endpoint logic (for DB files only, NOT Excel)
                # Excel vs Excel is handled above, so this should NOT include .xlsx
                if (orig_ext in ['.db', '.sqlite']) and (trans_ext in ['.db', '.sqlite']):
                    # Get table/sheet names for both
                    orig_tables = []
                    trans_tables = []
                    if orig_ext in ['.db', '.sqlite']:
                        resp = requests.get(f"{BACKEND_URL}/get-db-tables?filename={orig_filename}")
                        if resp.status_code == 200:
                            orig_tables = resp.json().get('tables', [])
                    if trans_ext in ['.db', '.sqlite']:
                        resp = requests.get(f"{BACKEND_URL}/get-db-tables?filename={trans_filename}")
                        if resp.status_code == 200:
                            trans_tables = resp.json().get('tables', [])
                    matching = [t for t in orig_tables if t in trans_tables]
                    if not matching:
                        st.warning("No matching tables/sheets found for comparison.")
                        return
                    for table in matching:
                        with st.expander(f"Table/Sheet: {table}", expanded=False):
                            # Load data for this table from both DB files
                            if orig_ext in ['.db', '.sqlite']:
                                orig_data_resp = requests.get(f"{BACKEND_URL}/get-dataset-data?filename={orig_filename}&table={table}&limit=10000", timeout=30)
                            if trans_ext in ['.db', '.sqlite']:
                                trans_data_resp = requests.get(f"{BACKEND_URL}/get-dataset-data?filename={trans_filename}&table={table}&limit=10000", timeout=30)
                            if orig_data_resp.status_code != 200 or trans_data_resp.status_code != 200:
                                st.error(f"❌ Error loading data for table/sheet: {table}")
                                continue
                            orig_df = pd.DataFrame(orig_data_resp.json().get('data', []))
                            trans_df = pd.DataFrame(trans_data_resp.json().get('data', []))
                            if orig_df.empty or trans_df.empty:
                                st.warning(f"Table/Sheet `{table}` is empty in one or both files.")
                                continue
                            # Render comparison in an expander
                            with st.expander(f"Table/Sheet: {table}", expanded=False):
                                render_comparison_content(orig_df, trans_df)
                    st.success("✅ All table/sheet comparisons complete.")
                    
                    # Add download button for transformed file
                    # Determine the transformed file path
                    import os
                    frontend_dir = os.path.dirname(os.path.abspath(__file__))
                    workspace_root = os.path.dirname(os.path.dirname(frontend_dir))
                    if trans_ext in ['.db', '.sqlite']:
                        trans_file_path = trans_filename if os.path.isabs(trans_filename) else os.path.abspath(os.path.join(workspace_root, 'data', 'transformations', trans_filename))
                        render_download_button(trans_file_path, trans_ext)
                    
                    return
                # CSV: treat as single table, show as expander with filename, load locally
                if orig_ext == '.csv' and trans_ext == '.csv':
                    import os
                    frontend_dir = os.path.dirname(os.path.abspath(__file__))
                    workspace_root = os.path.dirname(os.path.dirname(frontend_dir))
                    orig_path = orig_filename
                    trans_path = trans_filename
                    # If not absolute, join with correct workspace-level subfolders
                    if not os.path.isabs(orig_path):
                        orig_path = os.path.abspath(os.path.join(workspace_root, 'data', 'uploads', orig_filename))
                    if not os.path.isabs(trans_path):
                        trans_path = os.path.abspath(os.path.join(workspace_root, 'data', 'transformations', trans_filename))
                    try:
                        orig_df = pd.read_csv(orig_path)
                    except Exception as e:
                        st.error(f"❌ Error loading original CSV: {e}\nPath tried: {orig_path}")
                        return
                    try:
                        trans_df = pd.read_csv(trans_path)
                    except Exception as e:
                        st.error(f"❌ Error loading transformed CSV: {e}\nPath tried: {trans_path}")
                        return
                    if orig_df.empty or trans_df.empty:
                        st.error("❌ One or both datasets are empty!")
                        return
                    with st.expander(f"CSV File: {Path(original_table).name}", expanded=False):
                        render_comparison_content(orig_df, trans_df)
                    st.success("✅ CSV comparison complete.")
                    
                    # Add download button for transformed CSV file
                    render_download_button(trans_path, '.csv')
                    
                    return
                
                # Fallback: original logic for other types
                st.warning("Unsupported file type combination for detailed comparison.")
            except Exception as e:
                st.error(f"❌ Error generating report: {str(e)}")
                with st.expander("🔍 Technical Details"):
                    import traceback
                    st.code(traceback.format_exc())

