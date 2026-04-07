"""
AI Quality Analysis Page
"""
import streamlit as st
import json
import glob
import requests
from pathlib import Path
from services import APIClient
from utils.file_helpers import format_file_list, extract_filename_from_option
import plotly.graph_objects as go


BACKEND_URL = "http://localhost:8000"


def render_ai_analysis_page(api_client: APIClient):
    """Render the AI-powered data quality analysis page"""
    st.markdown("## 🤖 AI-Powered Data Quality Analysis")
    st.markdown("""
    <div class="info-box">
        📘 Upload <strong>comprehensive metadata JSON</strong> to get AI-powered quality recommendations.<br>
        ✅ LLM analyzes metadata statistics for quality insights<br>
        🎯 Generates quality score, anomalies, quality issues, and recommendations.
    </div>
    """, unsafe_allow_html=True)
    
    # Get available metadata JSON files
    # Both metadata_jsons and report_results are at project root, not in frontend
    project_root = Path(__file__).resolve().parent.parent.parent  # frontend/pages/ai_analysis.py -> project root
    metadata_jsons_1_dir = project_root / "metadata_jsons"
    metadata_jsons_2_dir = project_root / "report_results"
    
    metadata_jsons_1 = list(metadata_jsons_1_dir.glob("*.json")) if metadata_jsons_1_dir.exists() else []
    metadata_jsons_2 = list(metadata_jsons_2_dir.glob("*.json")) if metadata_jsons_2_dir.exists() else []
    all_metadata_files = metadata_jsons_1 + metadata_jsons_2
    
    if not all_metadata_files:
        st.warning("⚠️ No comprehensive metadata files found!")
        st.info("💡 **How to generate metadata:**")
        st.markdown("""
        1. Go to **View Reports** page
        2. Select a dataset
        3. Click **Generate Profiling Report** button to generate JSON metadata
        4. Return here to generate AI quality analysis
        """)
        st.stop()
    
    # Format file list with badges and sorting
    display_options, original_filenames = format_file_list(all_metadata_files, auto_detect_type=True)
    
    st.markdown("### 📋 Select Metadata JSON File")
    
    col1, col2 = st.columns([3, 1])
    with col1:
        selected_display = st.selectbox(
            "Choose comprehensive metadata file",
            options=display_options,
            help="Select a comprehensive metadata JSON from metadata_jsons or report_results folder"
        )
        
        # Extract actual filename from display option
        selected_metadata = extract_filename_from_option(selected_display)
        
        # Find the full path (check both folders using absolute paths)
        if selected_metadata in [f.name for f in metadata_jsons_1]:
            metadata_json_path = str(metadata_jsons_1_dir / selected_metadata)
        else:
            metadata_json_path = str(metadata_jsons_2_dir / selected_metadata)
        
        # Show metadata info and detect if it's a database file
        is_database_file = False
        dataset_name_from_json = None
        try:
            with open(metadata_json_path, 'r', encoding='utf-8') as f:
                metadata_content = json.load(f)
                
                # Handle database profiling JSON structure
                if metadata_content.get('dataset_type') == 'sqlite_db':
                    is_database_file = True
                    dataset_name_from_json = metadata_content.get('dataset_name', 'N/A')
                    
                    st.markdown("**📊 Metadata Summary:**")
                    st.markdown(f"- **Dataset**: {dataset_name_from_json}")
                    st.markdown(f"- **Type**: Database (SQLite)")
                    st.markdown(f"- **Total Tables**: {metadata_content.get('total_tables', 'N/A')}")
                    st.markdown(f"- **Profiled Tables**: {metadata_content.get('profiled_tables_count', 'N/A')}")
                    st.markdown(f"- **Generated**: {metadata_content.get('profiled_at', 'N/A')[:19]}")
                else:
                    # Handle both metadata_jsons and report_results JSON structures
                    metadata_info = metadata_content.get('metadata_info', {})
                    dataset_summary = metadata_content.get('dataset_summary', {})
                    
                    # If it's from report_results, use dataset_overview instead
                    if not dataset_summary:
                        dataset_summary = metadata_content.get('dataset_overview', {})
                    
                    st.markdown("**📊 Metadata Summary:**")
                    st.markdown(f"- **Dataset**: {metadata_info.get('table_name') or dataset_summary.get('name', 'N/A')}")
                    
                    # Safe number formatting
                    rows = dataset_summary.get('total_rows') or dataset_summary.get('rows', 'N/A')
                    if isinstance(rows, (int, float)):
                        st.markdown(f"- **Rows**: {rows:,}")
                    else:
                        st.markdown(f"- **Rows**: {rows}")
                    
                    st.markdown(f"- **Columns**: {dataset_summary.get('total_columns') or dataset_summary.get('columns', 'N/A')}")
                    
                    # Handle different missing percentage keys
                    missing_pct = (metadata_content.get('data_quality', {}).get('missing_percentage') or 
                                  dataset_summary.get('missing_percentage', 0))
                    if isinstance(missing_pct, (int, float)):
                        st.markdown(f"- **Missing**: {missing_pct:.2f}%")
                    else:
                        st.markdown(f"- **Missing**: {missing_pct}")
                    
                    timestamp = metadata_info.get('timestamp', 'N/A')
                    if timestamp != 'N/A' and len(timestamp) >= 19:
                        st.markdown(f"- **Generated**: {timestamp[:19]}")
                    else:
                        st.markdown(f"- **Generated**: {timestamp}")
        except Exception as e:
            st.error(f"Error reading metadata: {e}")
            import traceback
            st.error(f"Details: {traceback.format_exc()}")
    
    # If database file detected, show schema file selector
    selected_schema_path = None
    if is_database_file:
        st.markdown("### 📐 Select Database Schema JSON File")
        st.info("💡 **Database analysis requires schema context for accurate recommendations**")
        
        # Get available schema JSON files from data/schemas/
        schema_dir = project_root / "data" / "schemas"
        all_schema_files = list(schema_dir.glob("*.json")) if schema_dir.exists() else []
        
        if not all_schema_files:
            st.error("❌ No schema JSON files found in `data/schemas/` folder!")
            st.info("💡 Generate a schema file by profiling the database in the **View Reports** page")
            st.stop()
        
        # Format schema file list with badges and sorting
        schema_display_options, schema_original_filenames = format_file_list(all_schema_files, auto_detect_type=True)
        
        # Try to auto-select matching schema file
        default_schema_idx = 0
        if dataset_name_from_json:
            for idx, filename in enumerate(schema_original_filenames):
                if dataset_name_from_json in filename:
                    default_schema_idx = idx
                    break  # Use first (newest) match
        
        selected_schema_display = st.selectbox(
            "Choose database schema file",
            options=schema_display_options,
            index=default_schema_idx,
            help="Select the corresponding db_schema_*.json file for this database"
        )
        
        # Extract actual filename
        selected_schema = extract_filename_from_option(selected_schema_display)
        selected_schema_path = str(schema_dir / selected_schema)
        
        # Show schema info
        try:
            with open(selected_schema_path, 'r', encoding='utf-8') as f:
                schema_content = json.load(f)
                schema_metadata = schema_content.get('metadata', {})
                
                st.markdown("**📐 Schema Summary:**")
                st.markdown(f"- **Total Tables**: {schema_metadata.get('total_tables', 'N/A')}")
                st.markdown(f"- **Total Columns**: {schema_metadata.get('total_columns', 'N/A')}")
                st.markdown(f"- **Foreign Keys**: {schema_metadata.get('total_foreign_keys', 'N/A')}")
                st.markdown(f"- **Has Relationships**: {schema_metadata.get('has_relationships', 'N/A')}")
        except Exception as e:
            st.warning(f"Could not read schema file: {e}")
    
    with col2:
        st.markdown("<br>", unsafe_allow_html=True)
        analyze_button = st.button("🔍 Generate AI Analysis", type="primary", use_container_width=True)
    
    # Run analysis when button clicked
    if analyze_button:
        # Validate database workflow has schema selected
        if is_database_file and not selected_schema_path:
            st.error("❌ Please select a schema JSON file for database analysis")
            st.stop()
        
        if is_database_file:
            # DATABASE WORKFLOW - Per-table analysis with schema
            with st.spinner(f"🤖 AI is analyzing database tables... This may take 2-5 minutes..."):
                try:
                    st.info(f"📊 Using profile: `{Path(metadata_json_path).name}`")
                    st.info(f"📐 Using schema: `{Path(selected_schema_path).name}`")
                    
                    # Call database analysis endpoint
                    analysis_resp = requests.post(
                        f"{BACKEND_URL}/ai-analyze-database",
                        params={
                            "db_profile_path": metadata_json_path,
                            "db_schema_path": selected_schema_path
                        },
                        timeout=300
                    )
                    
                    if analysis_resp.status_code == 200:
                        result = analysis_resp.json()
                        
                        if result.get("success"):
                            analysis_data = result.get("analysis", {})
                            json_filename = result.get('filename')
                            
                            st.success(f"✅ **Database AI Analysis Complete!**")
                            st.success(f"💾 **Saved to:** `profiling_results/{json_filename}`")
                            
                            # Display overall summary with enhanced visualizations
                            overall_summary = analysis_data.get("overall_summary", {})
                            if overall_summary:
                                db_quality_score = overall_summary.get("database_quality_score", 0)
                                db_quality_grade = overall_summary.get("database_quality_grade", "N/A")
                                analyzed_tables = overall_summary.get("total_tables_analyzed", 0)
                                total_rows = overall_summary.get("total_rows_across_tables", 0)
                                data_distribution = overall_summary.get("data_distribution", {})
                                
                                # Determine quality level and colors
                                if db_quality_score >= 90:
                                    quality_level = "Excellent"
                                    quality_color = "🟢"
                                    quality_bg = "#d1fae5"
                                    quality_text = "#065f46"
                                    quality_border = "#10b981"
                                elif db_quality_score >= 70:
                                    quality_level = "Good"
                                    quality_color = "🟡"
                                    quality_bg = "#fef3c7"
                                    quality_text = "#78350f"
                                    quality_border = "#f59e0b"
                                elif db_quality_score >= 40:
                                    quality_level = "Fair"
                                    quality_color = "🟠"
                                    quality_bg = "#fed7aa"
                                    quality_text = "#7c2d12"
                                    quality_border = "#f97316"
                                else:
                                    quality_level = "Poor"
                                    quality_color = "🔴"
                                    quality_bg = "#fee2e2"
                                    quality_text = "#7f1d1d"
                                    quality_border = "#ef4444"
                                
                                # Overall Database Quality Score Card
                                st.markdown(f"""
                                <div style="background: linear-gradient(135deg, {quality_border}18 0%, {quality_border}06 100%); 
                                            border: 3px solid {quality_border}; border-radius: 25px; padding: 50px 40px; 
                                            text-align: center; margin: 30px 0; box-shadow: 0 15px 50px rgba(0,0,0,0.1);">
                                    <div style="font-size: 75px; font-weight: 900; color: {quality_border}; margin-bottom: 15px; letter-spacing: -3px; line-height: 1;">
                                        {db_quality_score}/100
                                    </div>
                                    <div style="font-size: 34px; font-weight: 800; color: {quality_text}; margin-bottom: 20px;">
                                        {quality_color} {quality_level} Database Quality
                                    </div>
                                    <div style="font-size: 16px; color: {quality_text}; opacity: 0.85; margin-bottom: 30px; max-width: 700px; margin-left: auto; margin-right: auto; line-height: 1.6;">
                                        Average quality across {analyzed_tables} tables with {total_rows:,} total records
                                    </div>
                                    <div style="margin: 0 auto; max-width: 700px;">
                                        <div style="margin-bottom: 12px;">
                                            <div style="font-size: 14px; font-weight: 700; color: #333; margin-bottom: 8px;">
                                                Overall Database Quality Score
                                            </div>
                                            <div style="height: 18px; background: #f0f0f0; border-radius: 16px; overflow: hidden; box-shadow: inset 0 2px 8px rgba(0,0,0,0.08); border: 2px solid #e0e0e0; display: flex; align-items: stretch; position: relative; padding: 0;">
                                                <div style="width: {db_quality_score}%; background: linear-gradient(90deg, {quality_border} 0%, {quality_border}dd 100%); display: flex; align-items: center; justify-content: center; padding: 0;">
                                                    <span style="font-size: 13px; font-weight: 700; color: white; text-shadow: 0 1px 2px rgba(0,0,0,0.2);">{db_quality_score}%</span>
                                                </div>
                                                <div style="width: {100 - db_quality_score}%; background: #f5f5f5; display: flex; align-items: center; justify-content: center; padding: 0;">
                                                    <span style="font-size: 13px; font-weight: 600; color: #999;">{100 - db_quality_score}%</span>
                                                </div>
                                            </div>
                                        </div>
                                        <div style="display: flex; justify-content: space-between; margin-top: 8px; font-size: 12px; color: #666;">
                                            <span>✓ Good Quality: <strong style="color: {quality_border};">{db_quality_score}</strong>/100</span>
                                            <span>⚠ Needs Improvement: <strong>{100 - db_quality_score}</strong>/100</span>
                                        </div>
                                    </div>
                                </div>
                                """, unsafe_allow_html=True)
                                
                                # Data Distribution Across Tables - Pie Chart
                                if data_distribution:
                                    st.markdown("### 📊 Data Distribution Across Tables")
                                    st.markdown(f"**Total Records:** {total_rows:,} rows across {analyzed_tables} tables")
                                    
                                    # Create pie chart for data distribution
                                    table_names = list(data_distribution.keys())
                                    row_counts = list(data_distribution.values())
                                    
                                    # Calculate percentages
                                    percentages = [(count / total_rows * 100) if total_rows > 0 else 0 for count in row_counts]
                                    
                                    # Color palette for tables
                                    table_colors = ['#667eea', '#764ba2', '#f093fb', '#4facfe', '#00f2fe', '#43e97b', '#38f9d7', '#fa709a', '#fee140']
                                    
                                    fig_distribution = go.Figure(data=[go.Pie(
                                        labels=[f"{name}<br>({count:,} rows)" for name, count in zip(table_names, row_counts)],
                                        values=row_counts,
                                        hole=0.3,
                                        marker=dict(
                                            colors=table_colors[:len(table_names)],
                                            line=dict(color='white', width=3)
                                        ),
                                        textposition='inside',
                                        textfont=dict(size=12, color='white', family='Arial Black'),
                                        hovertemplate='<b>%{label}</b><br>%{value:,} rows (%{percent})<extra></extra>',
                                        textinfo='label+percent'
                                    )])
                                    
                                    fig_distribution.update_layout(
                                        showlegend=True,
                                        height=500,
                                        font=dict(size=12, family='Arial'),
                                        paper_bgcolor='rgba(0,0,0,0)',
                                        plot_bgcolor='rgba(0,0,0,0)',
                                        margin=dict(l=0, r=0, t=0, b=0),
                                        legend=dict(
                                            orientation="v",
                                            yanchor="middle",
                                            y=0.5,
                                            xanchor="left",
                                            x=1.0,
                                            bgcolor='rgba(255,255,255,0.8)',
                                            bordercolor='#e5e7eb',
                                            borderwidth=1
                                        )
                                    )
                                    
                                    st.plotly_chart(fig_distribution, use_container_width=True, config={'displayModeBar': False}, key=f"db_distribution_{json_filename}")
                            
                            st.divider()
                            
                            # Display table-wise analysis with individual visualizations
                            tables_data = analysis_data.get("tables", {})
                            if tables_data:
                                st.markdown("### 📊 Per-Table Analysis")
                                st.info(f"💡 **Note:** Each table was analyzed independently - expand sections below to view details")
                                
                                for table_name, table_info in tables_data.items():
                                    if "error" in table_info:
                                        st.error(f"❌ {table_name}: {table_info.get('error')}")
                                        continue
                                    
                                    table_analysis = table_info.get("analysis", {})
                                    table_summary = table_analysis.get("table_summary", {})
                                    
                                    # Table quality score
                                    table_quality = table_summary.get("quality_score", 0)
                                    quality_grade = table_summary.get("quality_grade", "N/A")
                                    
                                    # Color coding based on score
                                    if table_quality >= 80:
                                        badge_color = "#10b981"
                                        badge_bg = "#d1fae5"
                                        badge_text = "#065f46"
                                    elif table_quality >= 60:
                                        badge_color = "#f59e0b"
                                        badge_bg = "#fef3c7"
                                        badge_text = "#78350f"
                                    else:
                                        badge_color = "#ef4444"
                                        badge_bg = "#fee2e2"
                                        badge_text = "#7f1d1d"
                                    
                                    with st.expander(f"🗂️ **{table_name}** - Quality: {table_quality}/100 (Grade: {quality_grade})", expanded=False):
                                        # Table Quality Score Card with Progress Bar
                                        st.markdown(f"""
                                        <div style="background: linear-gradient(135deg, {badge_color}18 0%, {badge_color}06 100%); 
                                                    border: 3px solid {badge_color}; border-radius: 15px; padding: 25px; 
                                                    text-align: center; margin: 15px 0;">
                                            <div style="font-size: 48px; font-weight: 900; color: {badge_color}; margin-bottom: 10px;">
                                                {table_quality}/100
                                            </div>
                                            <div style="font-size: 20px; font-weight: 700; color: {badge_text}; margin-bottom: 15px;">
                                                Table Quality Grade: {quality_grade}
                                            </div>
                                            <div style="font-size: 13px; color: {badge_text}; margin-bottom: 15px;">
                                                Rows: {table_info.get('row_count', 'N/A'):,} | Columns: {table_info.get('column_count', 'N/A')}
                                            </div>
                                            <div style="margin: 0 auto; max-width: 500px;">
                                                <div style="height: 16px; background: #f0f0f0; border-radius: 12px; overflow: hidden; border: 2px solid #e0e0e0; display: flex; align-items: stretch; padding: 0;">
                                                    <div style="width: {table_quality}%; background: linear-gradient(90deg, {badge_color} 0%, {badge_color}dd 100%); display: flex; align-items: center; justify-content: center;">
                                                        <span style="font-size: 11px; font-weight: 700; color: white;">{table_quality}%</span>
                                                    </div>
                                                    <div style="width: {100 - table_quality}%; background: #f5f5f5; display: flex; align-items: center; justify-content: center;">
                                                        <span style="font-size: 11px; font-weight: 600; color: #999;">{100 - table_quality}%</span>
                                                    </div>
                                                </div>
                                            </div>
                                        </div>
                                        """, unsafe_allow_html=True)
                                        
                                        # Quality Breakdown Pie Chart for this Table
                                        quality_breakdown = table_analysis.get("quality_breakdown", {})
                                        if quality_breakdown:
                                            st.markdown("#### 📊 Quality Breakdown")
                                            
                                            # Extract breakdown percentages
                                            good_quality_pct = quality_breakdown.get("good_quality_pct", table_quality)
                                            missing_pct = quality_breakdown.get("missing_data_pct", 0)
                                            duplicates_pct = quality_breakdown.get("duplicates_pct", 0)
                                            inconsistencies_pct = quality_breakdown.get("inconsistencies_pct", 0)
                                            outliers_pct = quality_breakdown.get("outliers_pct", 0)
                                            
                                            # Build pie chart data (only non-zero values)
                                            pie_labels = []
                                            pie_values = []
                                            pie_colors = []
                                            
                                            if good_quality_pct > 0:
                                                pie_labels.append(f"Good Quality ({good_quality_pct:.1f}%)")
                                                pie_values.append(good_quality_pct)
                                                pie_colors.append('#10b981')
                                            
                                            if missing_pct > 0:
                                                pie_labels.append(f"Missing Data ({missing_pct:.1f}%)")
                                                pie_values.append(missing_pct)
                                                pie_colors.append('#fca5a5')
                                            
                                            if duplicates_pct > 0:
                                                pie_labels.append(f"Duplicates ({duplicates_pct:.1f}%)")
                                                pie_values.append(duplicates_pct)
                                                pie_colors.append('#fcd34d')
                                            
                                            if inconsistencies_pct > 0:
                                                pie_labels.append(f"Inconsistencies ({inconsistencies_pct:.1f}%)")
                                                pie_values.append(inconsistencies_pct)
                                                pie_colors.append('#93c5fd')
                                            
                                            if outliers_pct > 0:
                                                pie_labels.append(f"Outliers ({outliers_pct:.1f}%)")
                                                pie_values.append(outliers_pct)
                                                pie_colors.append('#d8b4fe')
                                            
                                            if pie_values:
                                                fig_table_quality = go.Figure(data=[go.Pie(
                                                    labels=pie_labels,
                                                    values=pie_values,
                                                    hole=0,
                                                    marker=dict(colors=pie_colors, line=dict(color='white', width=2)),
                                                    textposition='inside',
                                                    textfont=dict(size=11, color='white', family='Arial'),
                                                    hovertemplate='<b>%{label}</b><br>%{value:.1f}%<extra></extra>',
                                                    textinfo='label+percent'
                                                )])
                                                
                                                fig_table_quality.update_layout(
                                                    showlegend=True,
                                                    height=350,
                                                    font=dict(size=11, family='Arial'),
                                                    paper_bgcolor='rgba(0,0,0,0)',
                                                    plot_bgcolor='rgba(0,0,0,0)',
                                                    margin=dict(l=0, r=0, t=0, b=0),
                                                    legend=dict(
                                                        orientation="h",
                                                        yanchor="bottom",
                                                        y=-0.2,
                                                        xanchor="center",
                                                        x=0.5
                                                    )
                                                )
                                                
                                                st.plotly_chart(fig_table_quality, use_container_width=True, config={'displayModeBar': False}, key=f"table_quality_{table_name}_{json_filename}")
                                        
                                        st.divider()
                                        
                                        # Key Insights - Expandable
                                        key_findings = table_summary.get("key_findings", [])
                                        if key_findings:
                                            with st.expander(f"🔍 **Key Insights** ({len(key_findings)} findings)", expanded=True):
                                                for idx, finding in enumerate(key_findings, 1):
                                                    st.markdown(f"""
                                                    <div style="background-color: #f0f9ff; border-left: 4px solid #3b82f6; 
                                                                padding: 12px; border-radius: 8px; margin-bottom: 10px;">
                                                        <strong style="color: #1e40af;">#{idx}</strong> {finding}
                                                    </div>
                                                    """, unsafe_allow_html=True)
                                        
                                        # Anomalies - Expandable
                                        anomalies = table_analysis.get("anomalies", [])
                                        if anomalies:
                                            with st.expander(f"🚨 **Detected Anomalies** ({len(anomalies)} issues)", expanded=False):
                                                for idx, anomaly in enumerate(anomalies, 1):
                                                    if isinstance(anomaly, dict):
                                                        col_name = anomaly.get('column', 'N/A')
                                                        # Fix: Use 'type' or 'description' for the issue
                                                        issue_type = anomaly.get('type', anomaly.get('issue', 'Unknown'))
                                                        issue_description = anomaly.get('description', anomaly.get('details', 'No details available'))
                                                        severity = anomaly.get('severity', 'medium')
                                                        
                                                        if severity == 'high':
                                                            severity_color = "#ef4444"
                                                            severity_bg = "#fee2e2"
                                                            severity_icon = "🔴"
                                                        elif severity == 'medium':
                                                            severity_color = "#f59e0b"
                                                            severity_bg = "#fef3c7"
                                                            severity_icon = "🟡"
                                                        else:
                                                            severity_color = "#10b981"
                                                            severity_bg = "#d1fae5"
                                                            severity_icon = "🟢"
                                                        
                                                        st.markdown(f"""
                                                        <div style="background-color: {severity_bg}; border-left: 4px solid {severity_color}; 
                                                                    padding: 12px; border-radius: 8px; margin-bottom: 10px;">
                                                            <strong>{severity_icon} #{idx} {col_name} - {issue_type.replace('_', ' ').title()}</strong><br>
                                                            <span style="color: #555; font-size: 13px;">{issue_description}</span>
                                                        </div>
                                                        """, unsafe_allow_html=True)
                                                    else:
                                                        st.warning(f"**#{idx}** {str(anomaly)}")
                                        
                                        # Quality Issues by Category - Expandable
                                        quality_issues = table_analysis.get("quality_issues", {})
                                        if quality_issues:
                                            total_issue_categories = sum(1 for v in quality_issues.values() if v)
                                            with st.expander(f"⚠️ **Quality Issues by Category** ({total_issue_categories} categories)", expanded=False):
                                                category_icons = {
                                                    'missing_data': '📊',
                                                    'constraint_violations': '🔒',
                                                    'data_type_issues': '🔤',
                                                    'cardinality_issues': '🔢'
                                                }
                                                
                                                for category, issues in quality_issues.items():
                                                    if issues and isinstance(issues, dict):
                                                        category_name = category.replace('_', ' ').title()
                                                        icon = category_icons.get(category, '⚠️')
                                                        
                                                        st.markdown(f"**{icon} {category_name}**")
                                                        
                                                        # Description
                                                        if 'description' in issues:
                                                            st.markdown(f"*{issues.get('description')}*")
                                                        
                                                        # Affected columns
                                                        if 'affected_columns' in issues:
                                                            affected = issues.get('affected_columns', [])
                                                            if affected:
                                                                st.markdown(f"**Affected Columns:** `{', '.join(affected)}`")
                                                        
                                                        # Violations
                                                        if 'violations' in issues:
                                                            violations = issues.get('violations', [])
                                                            if violations:
                                                                st.markdown("**Violations:**")
                                                                for v in violations:
                                                                    st.markdown(f"- {v}")
                                                        
                                                        # Impact
                                                        if 'impact' in issues:
                                                            st.markdown(f"**Impact:** {issues.get('impact')}")
                                                        
                                                        st.markdown("---")
                                        
                                        # Recommendations - Expandable
                                        recommendations = table_analysis.get("recommendations", [])
                                        if recommendations:
                                            with st.expander(f"💡 **All Recommendations** ({len(recommendations)} actions)", expanded=False):
                                                for idx, rec in enumerate(recommendations, 1):
                                                    if isinstance(rec, dict):
                                                        action = rec.get('action', 'N/A')
                                                        rationale = rec.get('rationale', '')
                                                        priority = rec.get('priority', 'medium')
                                                        sql_example = rec.get('sql_example', '')
                                                        
                                                        if priority == 'high':
                                                            priority_icon = "🔴"
                                                            priority_bg = "#fee2e2"
                                                            priority_border = "#ef4444"
                                                        elif priority == 'medium':
                                                            priority_icon = "🟡"
                                                            priority_bg = "#fef3c7"
                                                            priority_border = "#f59e0b"
                                                        else:
                                                            priority_icon = "🟢"
                                                            priority_bg = "#d1fae5"
                                                            priority_border = "#10b981"
                                                        
                                                        st.markdown(f"""
                                                        <div style="background-color: {priority_bg}; border-left: 4px solid {priority_border}; 
                                                                    padding: 14px; border-radius: 8px; margin-bottom: 12px;">
                                                            <strong style="font-size: 15px;">{priority_icon} #{idx}. {action}</strong><br>
                                                            <span style="color: #555; font-size: 13px; margin-top: 6px; display: block;">{rationale}</span>
                                                        </div>
                                                        """, unsafe_allow_html=True)
                                                        
                                                        if sql_example:
                                                            st.code(sql_example, language='sql')
                                                    else:
                                                        st.success(f"**{idx}.** {str(rec)}")
                                        
                                        # Column Observations - Expandable
                                        col_observations = table_analysis.get("column_observations", [])
                                        if col_observations:
                                            with st.expander(f"📋 **Column-Level Analysis** ({len(col_observations)} columns)", expanded=False):
                                                for obs in col_observations:
                                                    if isinstance(obs, dict):
                                                        col_name = obs.get('column', 'N/A')
                                                        observation = obs.get('observation', 'N/A')
                                                        recommendation = obs.get('recommendation', '')
                                                        
                                                        st.markdown(f"""
                                                        <div style="background-color: #f9fafb; border-left: 3px solid #6366f1; 
                                                                    padding: 10px; border-radius: 6px; margin-bottom: 8px;">
                                                            <strong style="color: #4338ca;">{col_name}</strong><br>
                                                            <span style="color: #374151; font-size: 13px;">{observation}</span>
                                                        </div>
                                                        """, unsafe_allow_html=True)
                                                        
                                                        if recommendation:
                                                            st.info(f"💡 **Recommendation:** {recommendation}")
                                                    else:
                                                        st.markdown(f"- {str(obs)}")
                                        
                                        # Schema info - Expandable (keep existing)
                                        schema_info = table_info.get("schema_info", {})
                                        if schema_info:
                                            with st.expander("📐 **Schema Context**", expanded=False):
                                                st.markdown(f"**Primary Keys:** {', '.join(schema_info.get('primary_keys', [])) or 'None'}")
                                                st.markdown(f"**Not Null Columns:** {', '.join(schema_info.get('not_null_columns', [])) or 'None'}")
                                                fks = schema_info.get('foreign_keys', [])
                                                if fks:
                                                    st.markdown("**Foreign Keys:**")
                                                    for fk in fks:
                                                        st.markdown(f"- `{fk.get('from_column')}` → `{fk.get('to_table')}.{fk.get('to_column')}`")
                            
                            st.divider()
                            
                            # Download button
                            json_str = json.dumps(analysis_data, indent=2, ensure_ascii=False)
                            st.download_button(
                                label="⬇️ Download Database Analysis JSON",
                                data=json_str,
                                file_name=json_filename,
                                mime="application/json",
                                use_container_width=True
                            )
                        else:
                            st.error(f"❌ Analysis failed: {result.get('error', 'Unknown error')}")
                            with st.expander("🔍 Error Details"):
                                st.json(result)
                    else:
                        st.error(f"❌ Backend error: {analysis_resp.status_code}")
                        st.error(analysis_resp.text[:500])
                
                except requests.exceptions.Timeout:
                    st.error("❌ Request timed out. Database analysis is taking longer than expected. Please try again.")
                except Exception as e:
                    st.error(f"❌ Error during database analysis: {str(e)}")
                    with st.expander("🔍 Technical Details"):
                        import traceback
                        st.code(traceback.format_exc())
        
        else:
            # CSV/EXCEL WORKFLOW - Original logic unchanged
            with st.spinner(f"🤖 AI is analyzing metadata... This may take 30-90 seconds..."):
                try:
                    # metadata_json_path is already set above with absolute path
                    # Just verify it exists before sending
                    if not Path(metadata_json_path).exists():
                        st.error(f"❌ Metadata file not found: {metadata_json_path}")
                        st.stop()
                    
                    # Call AI analysis endpoint with absolute metadata path
                    analysis_resp = requests.post(
                        f"{BACKEND_URL}/ai-analyze-from-metadata",
                        params={"metadata_json_path": metadata_json_path},
                        timeout=180
                    )
                    
                    if analysis_resp.status_code == 200:
                        result = analysis_resp.json()
                        
                        if result.get("success"):
                            # Get the JSON file path and read it
                            json_file_path = result.get('json_path')
                            json_filename = result.get('filename')
                            
                            # Read the analysis JSON for display and download
                            analysis_data = result.get("analysis", {})
                            
                            # Validate analysis_data is a dictionary
                            if not isinstance(analysis_data, dict):
                                st.error(f"❌ **Error:** Analysis data is invalid format")
                                st.stop()
                            
                            # Success message
                            st.success(f"✅ **AI Analysis Complete!**")
                            st.success(f"💾 **Saved to:** `profiling_results/{json_filename}`")
                            
                            # Display quality score with advanced UI and pie chart
                            analysis_summary = analysis_data.get('analysis_summary', {})
                            anomalies = analysis_data.get("anomalies", [])
                            quality_issues = analysis_data.get("quality_issues", {})
                            
                            if analysis_summary:
                                quality_score = analysis_summary.get('quality_score', 0)
                                
                                # Determine quality level with improved messaging
                                if quality_score >= 90:
                                    quality_level = "Excellent"
                                    quality_color = "🟢"
                                    quality_bg = "#d1fae5"
                                    quality_text = "#065f46"
                                    quality_border = "#10b981"
                                    quality_message = "Your data is exceptionally well-maintained. Continue monitoring and maintaining current standards."
                                elif quality_score >= 70:
                                    quality_level = "Good"
                                    quality_color = "🟡"
                                    quality_bg = "#fef3c7"
                                    quality_text = "#78350f"
                                    quality_border = "#f59e0b"
                                    quality_message = "Your data quality is satisfactory, but targeted improvements are still needed to reach excellence."
                                elif quality_score >= 40:
                                    quality_level = "Fair"
                                    quality_color = "🟠"
                                    quality_bg = "#fed7aa"
                                    quality_text = "#7c2d12"
                                    quality_border = "#f97316"
                                    quality_message = "Your data requires significant improvements. Review recommendations and quality issues below."
                                else:
                                    quality_level = "Poor"
                                    quality_color = "🔴"
                                    quality_bg = "#fee2e2"
                                    quality_text = "#7f1d1d"
                                    quality_border = "#ef4444"
                                    quality_message = "Your data needs urgent attention. Critical issues must be addressed immediately."
                                
                                # Advanced quality score display with CSS animations
                                st.markdown("""
                                <style>
                                    @keyframes slideInDown {
                                        from {
                                            opacity: 0;
                                            transform: translateY(-30px);
                                        }
                                        to {
                                            opacity: 1;
                                            transform: translateY(0);
                                        }
                                    }
                                
                                    @keyframes progressFill {
                                        from {
                                            width: 0%;
                                        }
                                        to {
                                            width: 100%;
                                        }
                                    }
                                
                                    @keyframes float {
                                        0%, 100% { transform: translateY(0px); }
                                        50% { transform: translateY(-10px); }
                                    }
                                
                                    .quality-score-card {
                                        animation: slideInDown 0.6s cubic-bezier(0.34, 1.56, 0.64, 1);
                                    }
                                
                                    .pie-container {
                                        animation: float 3s ease-in-out infinite;
                                    }
                                </style>
                                """, unsafe_allow_html=True)
                            
                                st.markdown(f"""
                                <div class="quality-score-card" style="background: linear-gradient(135deg, {quality_border}18 0%, {quality_border}06 100%); 
                                            border: 3px solid {quality_border}; border-radius: 25px; padding: 50px 40px; 
                                            text-align: center; margin: 30px 0; box-shadow: 0 15px 50px rgba(0,0,0,0.1);">
                                    <div style="font-size: 75px; font-weight: 900; color: {quality_border}; margin-bottom: 15px; letter-spacing: -3px; line-height: 1;">
                                        {quality_score}/100
                                    </div>
                                    <div style="font-size: 34px; font-weight: 800; color: {quality_text}; margin-bottom: 20px;">
                                        {quality_color} {quality_level} Data Quality
                                    </div>
                                    <div style="font-size: 16px; color: {quality_text}; opacity: 0.85; margin-bottom: 30px; max-width: 700px; margin-left: auto; margin-right: auto; line-height: 1.6;">
                                        {quality_message}
                                    </div>
                                    <div style="margin: 0 auto; max-width: 700px; ">
                                        <div style="margin-bottom: 12px;">
                                            <div style="font-size: 14px; font-weight: 700; color: #333; margin-bottom: 8px;">
                                                Data Quality Score
                                            </div>
                                            <div style="height: 18px; background: #f0f0f0; border-radius: 16px; overflow: hidden; box-shadow: inset 0 2px 8px rgba(0,0,0,0.08); border: 2px solid #e0e0e0; display: flex; align-items: stretch; position: relative; padding: 0;">
                                                <!-- Good Quality Segment -->
                                                <div style="width: {quality_score}%; background: linear-gradient(90deg, {quality_border} 0%, {quality_border}dd 100%); display: flex; align-items: center; justify-content: center; padding: 0; animation: progressFill 1.5s ease-out forwards;">
                                                    <span style="font-size: 13px; font-weight: 700; color: white; text-shadow: 0 1px 2px rgba(0,0,0,0.2);">{quality_score}%</span>
                                                </div>
                                                <!-- Remaining Gap -->
                                                <div style="width: {100 - quality_score}%; background: #f5f5f5; display: flex; align-items: center; justify-content: center; padding: 0;">
                                                    <span style="font-size: 13px; font-weight: 600; color: #999;">{100 - quality_score}%</span>
                                                </div>
                                            </div>
                                        </div>
                                        <div style="display: flex; justify-content: space-between; margin-top: 8px; font-size: 12px; color: #666;">
                                            <span>✓ Good Quality: <strong style="color: {quality_border};">{quality_score}</strong>/100</span>
                                            <span>⚠ Needs Improvement: <strong>{100 - quality_score}</strong>/100</span>
                                        </div>
                                    </div>
                                </div>
                                """, unsafe_allow_html=True)
                            
                                # Create comprehensive pie chart for quality breakdown
                                st.markdown("### 📊 Quality Breakdown Analysis")
                            
                                # Calculate metrics for pie chart
                                completeness_issues = len(quality_issues.get('completeness', {}))
                                validity_issues = len(quality_issues.get('validity', {}))
                                uniqueness_issues = len(quality_issues.get('uniqueness', {}))
                                consistency_issues = len(quality_issues.get('consistency', {}))
                                anomaly_count = len(anomalies)
                            
                                # Calculate issue percentages from the remaining gap (100 - quality_score)
                                remaining_gap = 100 - quality_score
                                total_issues = completeness_issues + validity_issues + uniqueness_issues + consistency_issues + anomaly_count
                            
                                # Distribute remaining gap among issues proportionally
                                if total_issues > 0:
                                    completeness_pct = (completeness_issues / total_issues) * remaining_gap
                                    validity_pct = (validity_issues / total_issues) * remaining_gap
                                    uniqueness_pct = (uniqueness_issues / total_issues) * remaining_gap
                                    consistency_pct = (consistency_issues / total_issues) * remaining_gap
                                    anomaly_pct = (anomaly_count / total_issues) * remaining_gap
                                else:
                                    completeness_pct = validity_pct = uniqueness_pct = consistency_pct = anomaly_pct = 0
                            
                                # Create pie chart data - only include items with non-zero values
                                labels = []
                                sizes = []
                                colors = []
                            
                                # Always show good quality data
                                labels.append(f"Good Quality Data ({quality_score}%)")
                                sizes.append(quality_score)
                                colors.append('#10b981')  # Keep green as is
                            
                                # Add issues only if they have values
                                if completeness_pct > 0:
                                    labels.append(f"Completeness Issues ({completeness_issues} fields)")
                                    sizes.append(completeness_pct)
                                    colors.append('#fca5a5')  # Light red
                            
                                if validity_pct > 0:
                                    labels.append(f"Validity Issues ({validity_issues} fields)")
                                    sizes.append(validity_pct)
                                    colors.append('#fcd34d')  # Light yellow
                            
                                if uniqueness_pct > 0:
                                    labels.append(f"Uniqueness Issues ({uniqueness_issues} fields)")
                                    sizes.append(uniqueness_pct)
                                    colors.append('#93c5fd')  # Light blue
                            
                                if consistency_pct > 0:
                                    labels.append(f"Consistency Issues ({consistency_issues} fields)")
                                    sizes.append(consistency_pct)
                                    colors.append('#a5f3fc')  # Light cyan
                            
                                if anomaly_pct > 0:
                                    labels.append(f"Anomalies Detected ({anomaly_count} issues)")
                                    sizes.append(anomaly_pct)
                                    colors.append('#d8b4fe')  # Light purple
                            
                                fig = go.Figure(data=[go.Pie(
                                    labels=labels,
                                    values=sizes,
                                    hole=0,
                                    marker=dict(colors=colors, line=dict(color='white', width=3)),
                                    textposition='inside',
                                    textfont=dict(size=12, color='white', family='Arial Black'),
                                    hovertemplate='<b>%{label}</b><br>%{value:.1f}%<extra></extra>',
                                    textinfo='label+percent'
                                )])
                            
                                fig.update_layout(
                                    showlegend=True,
                                    height=500,
                                    font=dict(size=12, family='Arial'),
                                    paper_bgcolor='rgba(0,0,0,0)',
                                    plot_bgcolor='rgba(0,0,0,0)',
                                    margin=dict(l=0, r=0, t=0, b=0),
                                    legend=dict(
                                        orientation="v",
                                        yanchor="middle",
                                        y=0.5,
                                        xanchor="left",
                                        x=1.0,
                                        bgcolor='rgba(255,255,255,0.8)',
                                        bordercolor='#e5e7eb',
                                        borderwidth=1
                                    )
                                )
                            
                                st.plotly_chart(fig, use_container_width=True, config={'displayModeBar': False}, key=f"csv_quality_breakdown_{json_filename}")
                        
                            st.divider()
                        
                            # Display Anomalies with expander - FIXED to show column + issue
                            if anomalies:
                                with st.expander(f"🚨 **Detected Anomalies** ({len(anomalies)} issues)", expanded=False):
                                    for idx, anomaly in enumerate(anomalies, 1):
                                        if isinstance(anomaly, dict):
                                            # Extract column and issue correctly from JSON structure
                                            column_name = anomaly.get('column', 'Unknown Column')
                                            # Fix: Use 'type' or 'description' for the issue
                                            issue_type = anomaly.get('type', anomaly.get('issue', 'Unknown'))
                                            anomaly_details = anomaly.get('description', anomaly.get('details', 'No details available'))
                                            severity = anomaly.get('severity', 'medium')
                                        
                                            # Color code by severity
                                            if severity == 'high' or 'high' in severity.lower():
                                                severity_color = "🔴"
                                                severity_bg = "#fee2e2"
                                                severity_border = "#ef4444"
                                            elif severity == 'medium' or 'medium' in severity.lower():
                                                severity_color = "�"
                                                severity_bg = "#fef3c7"
                                                severity_border = "#f59e0b"
                                            else:  # low
                                                severity_color = "�"
                                                severity_bg = "#d1fae5"
                                                severity_border = "#10b981"
                                        
                                            st.markdown(f"""
                                            <div style="background-color: {severity_bg}; border-left: 5px solid {severity_border}; 
                                                        padding: 16px; border-radius: 10px; margin-bottom: 14px; box-shadow: 0 2px 8px rgba(0,0,0,0.05);">
                                                <strong style="font-size: 16px;">{severity_color} #{idx} {column_name} - {issue_type.replace('_', ' ').title()}</strong><br>
                                                <span style="color: #555; font-size: 14px; margin-top: 8px; display: block;">{anomaly_details}</span>
                                            </div>
                                            """, unsafe_allow_html=True)
                                        else:
                                            st.warning(f"**#{idx}** {str(anomaly)}")
                        
                            st.divider()
                        
                            # Display Quality Issues with expander
                            quality_issues = analysis_data.get("quality_issues", {})
                            if quality_issues:
                                with st.expander("⚠️ **Quality Issues by Category**", expanded=False):
                                    for category, issues in quality_issues.items():
                                        if issues:
                                            # Category header with icon
                                            category_icons = {
                                                'completeness': '📊',
                                                'consistency': '🔄',
                                                'uniqueness': '🔐',
                                                'timeliness': '⏰',
                                                'validity': '✅',
                                                'accuracy': '🎯'
                                            }
                                            icon = category_icons.get(category.lower(), '📋')
                                        
                                            st.markdown(f"### {icon} {category.capitalize()}")
                                        
                                            if isinstance(issues, dict):
                                                for issue_name, issue_details in issues.items():
                                                    st.markdown(f"""
                                                    <div style="background-color: #f0f9ff; border-left: 4px solid #0ea5e9; 
                                                                padding: 12px; border-radius: 6px; margin-bottom: 10px;">
                                                        <strong>📌 {issue_name}</strong><br>
                                                        <span style="color: #666; font-size: 13px;">{str(issue_details)}</span>
                                                    </div>
                                                    """, unsafe_allow_html=True)
                                            else:
                                                st.info(str(issues))
                        
                            st.divider()
                        
                            # Display Recommendations with expander
                            recommendations = analysis_data.get("recommendations", [])
                            if recommendations:
                                with st.expander(f"💡 **AI Recommendations** ({len(recommendations)} suggestions)", expanded=False):
                                    for idx, rec in enumerate(recommendations, 1):
                                        if isinstance(rec, dict):
                                            action = rec.get('action', 'Action')
                                            rationale = rec.get('rationale', '')
                                            priority = rec.get('priority', 'medium')
                                        
                                            # Priority color coding - matching anomalies style
                                            if priority == 'high':
                                                priority_emoji = "🔴"
                                                priority_bg = "#fee2e2"
                                                priority_border = "#ef4444"
                                            elif priority == 'medium':
                                                priority_emoji = "🟠"
                                                priority_bg = "#fed7aa"
                                                priority_border = "#f97316"
                                            else:
                                                priority_emoji = "🟢"
                                                priority_bg = "#d1fae5"
                                                priority_border = "#10b981"
                                        
                                            st.markdown(f"""
                                            <div style="background-color: {priority_bg}; border-left: 5px solid {priority_border}; 
                                                        padding: 16px; border-radius: 10px; margin-bottom: 14px; box-shadow: 0 2px 8px rgba(0,0,0,0.05);">
                                                <strong style="font-size: 16px;">{priority_emoji} {idx}. {action}</strong><br>
                                                <span style="color: #555; font-size: 14px; margin-top: 8px; display: block;">{rationale}</span>
                                            </div>
                                            """, unsafe_allow_html=True)
                                        else:
                                            st.success(f"**{idx}.** {str(rec)}")
                        
                            st.divider()
                        
                            # Display Key Insights with expander
                            insights = analysis_data.get("insights", {})
                            if insights:
                                with st.expander("🔍 **Key Insights & Analysis**", expanded=False):
                                    col1, col2 = st.columns(2)
                                
                                    # Key Findings
                                    key_findings = insights.get('key_findings', [])
                                    if key_findings:
                                        with col1:
                                            st.markdown("### 📌 Key Findings")
                                            for finding in key_findings[:5]:
                                                st.markdown(f"""
                                                <div style="background-color: #f3f4f6; padding: 12px; border-radius: 6px; 
                                                            margin-bottom: 8px; border-left: 3px solid #667eea;">
                                                    {finding}
                                                </div>
                                                """, unsafe_allow_html=True)
                                
                                    # Strengths
                                    strengths = insights.get('strengths', [])
                                    if strengths:
                                        with col2:
                                            st.markdown("### 💪 Strengths")
                                            for strength in strengths[:5]:
                                                st.markdown(f"""
                                                <div style="background-color: #d1fae5; padding: 12px; border-radius: 6px; 
                                                            margin-bottom: 8px; border-left: 3px solid #10b981;">
                                                    ✅ {strength}
                                                </div>
                                                """, unsafe_allow_html=True)
                                
                                    st.divider()
                                
                                    col3, col4 = st.columns(2)
                                
                                    # Weaknesses
                                    weaknesses = insights.get('weaknesses', [])
                                    if weaknesses:
                                        with col3:
                                            st.markdown("### ⚡ Areas for Improvement")
                                            for weakness in weaknesses[:5]:
                                                st.markdown(f"""
                                                <div style="background-color: #fee2e2; padding: 12px; border-radius: 6px; 
                                                            margin-bottom: 8px; border-left: 3px solid #ef4444;">
                                                    ⚠️ {weakness}
                                                </div>
                                                """, unsafe_allow_html=True)
                                
                                    # Quick Wins
                                    quick_wins = insights.get('quick_wins', [])
                                    if quick_wins:
                                        with col4:
                                            st.markdown("### ⚡ Quick Wins")
                                            for quick_win in quick_wins[:5]:
                                                st.markdown(f"""
                                                <div style="background-color: #fef3c7; padding: 12px; border-radius: 6px; 
                                                            margin-bottom: 8px; border-left: 3px solid #f59e0b;">
                                                    🚀 {quick_win}
                                                </div>
                                                """, unsafe_allow_html=True)
                            
                            st.divider()
                            
                            # Download button
                            if analysis_data:
                                json_str = json.dumps(analysis_data, indent=2, ensure_ascii=False)
                                st.download_button(
                                    label="⬇️ Download Complete Analysis JSON",
                                    data=json_str,
                                    file_name=json_filename,
                                    mime="application/json",
                                    use_container_width=True
                                )
                        else:
                            st.error(f"❌ Analysis failed: {result.get('error', 'Unknown error')}")
                    else:
                        st.error(f"❌ Backend error: {analysis_resp.status_code} - {analysis_resp.text[:200]}")
                
                except requests.exceptions.Timeout:
                    st.error("❌ Request timed out. Analysis is taking longer than expected. Please try again.")
                except requests.exceptions.ConnectionError:
                    st.error("❌ Failed to connect to backend. Make sure the backend server is running.")
                except Exception as e:
                    st.error(f"❌ Error during analysis: {str(e)}")
                    with st.expander("🔍 Technical Details"):
                        import traceback
                        st.code(traceback.format_exc())


