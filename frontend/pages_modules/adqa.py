"""
ADQA Analysis - Comprehensive Data Recommendations Page
Combines AI quality analysis with metadata for intelligent recommendations
"""
import streamlit as st
import requests
import json
from pathlib import Path
import glob
import io
from utils.file_helpers import format_file_list, extract_filename_from_option

# Try to import PDF and DOCX libraries
try:
    import fitz  # PyMuPDF
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False

try:
    from docx import Document
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False


def extract_text_from_file(uploaded_file) -> str:
    """
    Extract text from uploaded file (PDF, DOCX, or TXT).
    Uses PyMuPDF (fitz) for PDF and python-docx for DOCX.
    
    Args:
        uploaded_file: Streamlit uploaded file object
        
    Returns:
        Extracted text as string
    """
    try:
        file_extension = Path(uploaded_file.name).suffix.lower()
        
        if file_extension == '.txt':
            # Text file
            return uploaded_file.read().decode('utf-8')
        
        elif file_extension == '.pdf':
            # PDF file using PyMuPDF (fitz)
            if not PDF_AVAILABLE:
                st.error("⚠️ PyMuPDF library not installed. Please install it: `pip install PyMuPDF`")
                return ""
            
            try:
                # Open PDF from bytes
                pdf_document = fitz.open(stream=uploaded_file.read(), filetype="pdf")
                text = ""
                
                # Extract text from all pages
                for page_num in range(len(pdf_document)):
                    page = pdf_document[page_num]
                    # Use get_text() for standard text extraction
                    text += page.get_text() + "\n"
                
                pdf_document.close()
                return text
            except Exception as e:
                st.error(f"❌ Error reading PDF: {str(e)}")
                return ""
        
        elif file_extension == '.docx':
            # Word document using python-docx
            if not DOCX_AVAILABLE:
                st.error("⚠️ python-docx library not installed. Please install it: `pip install python-docx`")
                return ""
            
            try:
                doc = Document(io.BytesIO(uploaded_file.read()))
                text = ""
                
                # Extract text from paragraphs
                for paragraph in doc.paragraphs:
                    text += paragraph.text + "\n"
                
                # Also extract from tables
                for table in doc.tables:
                    for row in table.rows:
                        for cell in row.cells:
                            text += cell.text + "\n"
                
                return text
            except Exception as e:
                st.error(f"❌ Error reading DOCX: {str(e)}")
                return ""
        
        else:
            st.error(f"❌ Unsupported file format: {file_extension}")
            return ""
    
    except Exception as e:
        st.error(f"❌ Error processing file: {str(e)}")
        return ""


BACKEND_URL = "http://localhost:8000"


def render_adqa_page(api_client=None):
    """Render the ADQA recommendations page with comprehensive analysis
    
    Args:
        api_client: Optional API client (for consistency with other page renderers)
    """
    
    st.markdown("## 🔍 ADQA Analysis - Comprehensive Data Recommendations")
    st.markdown("""
    <div class="info-box">
        📘 Combine <strong>AI Analysis insights</strong> + <strong>Comprehensive Metadata</strong> for intelligent recommendations.<br>
        ✅ No raw data to LLM • Type intelligence enabled • Quality-aware transformations<br>
        🎯 LLM generates code with reasons and expected outcomes.
    </div>
    """, unsafe_allow_html=True)
    
    # Get available JSON files from both folders
    project_root = Path(__file__).resolve().parent.parent.parent
    
    metadata_jsons_1_dir = project_root / "metadata_jsons"
    metadata_jsons_2_dir = project_root / "report_results"
    profiling_results_dir = project_root / "profiling_results"
    
    # Collect all metadata files
    all_metadata_files = []
    if metadata_jsons_1_dir.exists():
        all_metadata_files.extend(list(metadata_jsons_1_dir.glob("*.json")))
    if metadata_jsons_2_dir.exists():
        all_metadata_files.extend(list(metadata_jsons_2_dir.glob("*.json")))
    
    # Collect AI analysis files
    all_ai_analysis_files = list(profiling_results_dir.glob("*.json")) if profiling_results_dir.exists() else []
    
    if not all_metadata_files:
        st.warning("⚠️ No comprehensive metadata files found!")
        st.info("💡 **How to generate metadata:**")
        st.markdown("""
        1. Go to **View Reports** page
        2. Select a dataset
        3. Click **Generate Profiling Report** button to generate JSON metadata
        4. Return here to generate recommendations
        """)
        st.stop()
    
    # Format file lists with badges and sorting
    metadata_display_options, metadata_original_filenames = format_file_list(all_metadata_files, auto_detect_type=True)
    ai_display_options, ai_original_filenames = format_file_list(all_ai_analysis_files, auto_detect_type=True)
    
    st.markdown("### 📋 Step 1: Select Input Files")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("#### 🔹 Select Comprehensive Metadata JSON")
        selected_metadata_display = st.selectbox(
            "Choose comprehensive metadata file",
            options=metadata_display_options,
            help="Select a comprehensive metadata JSON from metadata_jsons or report_results folder (contains all statistics, NO raw data)"
        )
        
        # Extract actual filename
        selected_metadata = extract_filename_from_option(selected_metadata_display)
        
        # Find the full path
        metadata_json_path = None
        for f in all_metadata_files:
            if f.name == selected_metadata:
                metadata_json_path = str(f)
                break
        
        # Show metadata info
        if metadata_json_path:
            try:
                with open(metadata_json_path, 'r', encoding='utf-8') as f:
                    metadata_content = json.load(f)
                    
                    # Handle both metadata_jsons and report_results JSON structures
                    metadata_info = metadata_content.get('metadata_info', {})
                    dataset_summary = metadata_content.get('dataset_summary', {})
                    
                    # Check if it's a database metadata
                    is_database = metadata_content.get('dataset_type') == 'sqlite_db' or 'tables' in metadata_content
                    
                    if is_database:
                        # DATABASE METADATA DISPLAY
                        st.markdown("**🗄️ Database Metadata Summary:**")
                        st.markdown(f"- **Database**: {metadata_content.get('database_file', metadata_content.get('dataset_name', 'N/A'))}")
                        st.markdown(f"- **Total Tables**: {metadata_content.get('total_tables', len(metadata_content.get('tables', {})))}")
                        
                        profiled_tables = metadata_content.get('profiled_tables', [])
                        if profiled_tables:
                            st.markdown(f"- **Tables**: {', '.join(profiled_tables)}")
                        
                        # Show total rows across all tables
                        tables_data = metadata_content.get('tables', {})
                        total_rows = sum(
                            table.get('profiling_data', {}).get('table', {}).get('n', 0)
                            for table in tables_data.values()
                        )
                        st.markdown(f"- **Total Rows (all tables)**: {total_rows:,}")
                        st.markdown(f"- **Generated**: {metadata_content.get('profiled_at', 'N/A')[:19]}")
                    else:
                        # SINGLE TABLE (CSV/EXCEL) METADATA DISPLAY
                        # If it's from report_results, use dataset_overview instead
                        if not dataset_summary:
                            dataset_summary = metadata_content.get('dataset_overview', {})
                        
                        st.markdown("**📊 Metadata Summary:**")
                        st.markdown(f"- **Dataset**: {metadata_info.get('table_name') or dataset_summary.get('name', 'N/A')}")
                        st.markdown(f"- **Rows**: {dataset_summary.get('total_rows') or dataset_summary.get('rows', 'N/A'):,}")
                        st.markdown(f"- **Columns**: {dataset_summary.get('total_columns') or dataset_summary.get('columns', 'N/A')}")
                        
                        # Handle different missing percentage keys
                        missing_pct = (metadata_content.get('data_quality', {}).get('missing_percentage') or 
                                      dataset_summary.get('missing_percentage', 0))
                        st.markdown(f"- **Missing**: {missing_pct:.2f}%")
                        st.markdown(f"- **Generated**: {metadata_info.get('timestamp', 'N/A')[:19]}")
            except Exception as e:
                st.error(f"Error reading metadata: {e}")
        
        st.markdown("#### 🔹 Select AI Analysis Results JSON (Optional)")
        use_ai_analysis = st.checkbox(
            "Include AI Analysis insights for better accuracy",
            value=True,
            help="Combine quality insights from AI Analysis with metadata for intelligent recommendations"
        )
        
        selected_ai_analysis = None
        ai_analysis_json_path = None
        
        if use_ai_analysis:
            if ai_display_options:  # Check if AI analysis files exist
                selected_ai_display = st.selectbox(
                    "Choose AI Analysis results JSON",
                    options=ai_display_options,
                    help="Select a JSON file from profiling_results folder (AI quality analysis)"
                )
                
                # Extract actual filename
                selected_ai_analysis = extract_filename_from_option(selected_ai_display)
                
                # Find full path for AI analysis
                for f in all_ai_analysis_files:
                    if f.name == selected_ai_analysis:
                        ai_analysis_json_path = str(f)
                        break
                
                # Show AI analysis info
                if ai_analysis_json_path:
                    try:
                        with open(ai_analysis_json_path, 'r', encoding='utf-8') as f:
                            ai_content = json.load(f)
                            
                            # Check if it's database AI analysis
                            is_db_analysis = 'tables' in ai_content or ai_content.get('dataset_type') == 'sqlite_db'
                            
                            if is_db_analysis:
                                # DATABASE AI ANALYSIS DISPLAY
                                st.markdown("**🤖 Database AI Analysis Summary:**")
                                
                                overall_summary = ai_content.get('overall_summary', {})
                                db_quality_score = overall_summary.get('database_quality_score', 0)
                                total_tables = ai_content.get('total_tables', len(ai_content.get('tables', {})))
                                
                                st.markdown(f"- **Overall Quality Score**: {db_quality_score}/100")
                                st.markdown(f"- **Tables Analyzed**: {total_tables}")
                                
                                # Calculate average quality from tables
                                tables_analysis = ai_content.get('tables', {})
                                if tables_analysis:
                                    quality_scores = []
                                    for table_info in tables_analysis.values():
                                        analysis = table_info.get('analysis', {})
                                        table_summary = analysis.get('table_summary', {})
                                        score = table_summary.get('quality_score', 0)
                                        if score > 0:
                                            quality_scores.append(score)
                                    
                                    if quality_scores:
                                        avg_quality = sum(quality_scores) / len(quality_scores)
                                        st.markdown(f"- **Average Table Quality**: {avg_quality:.1f}/100")
                                    else:
                                        st.markdown(f"- **Average Table Quality**: N/A (no data in tables)")
                            else:
                                # SINGLE TABLE AI ANALYSIS DISPLAY
                                ai_summary = ai_content.get('analysis_summary', {})
                                
                                st.markdown("**🤖 AI Analysis Summary:**")
                                st.markdown(f"- **Quality Score**: {ai_summary.get('quality_score', 'N/A')}")
                                st.markdown(f"- **Quality Grade**: {ai_summary.get('quality_grade', 'N/A')}")
                                st.markdown(f"- **Data Maturity**: {ai_summary.get('data_maturity', 'N/A')}")
                                st.markdown(f"- **Pipeline Readiness**: {ai_summary.get('pipeline_readiness', ai_summary.get('ml_readiness', 'N/A'))}")
                    except Exception as e:
                        st.warning(f"Could not read AI analysis preview: {e}")
            else:
                st.warning("⚠️ No AI Analysis JSON files found in profiling_results folder")
                st.info("💡 Generate AI Analysis first from the 'AI Quality Analysis' page")
                use_ai_analysis = False
    
    with col2:
        st.markdown("#### 🔹 User Requirements (Optional)")
        use_client_requirements = st.checkbox(
            "Add Custom Requirements",
            value=False,
            help="Check this box to specify custom business requirements"
        )
        
        # Initialize session state for requirements if not exists
        if 'user_requirements' not in st.session_state:
            st.session_state.user_requirements = None
        
        client_requirements = None
        if use_client_requirements:
            st.markdown("**📄 Upload or Enter Requirements:**")
            
            # Create tabs for different input methods
            req_tab1, req_tab2, req_tab3 = st.tabs(["📝 Text Area", "📎 Upload File", "📋 Combined"])
            
            with req_tab1:
                # Text area input
                client_requirements = st.text_area(
                    "Enter your business requirements directly",
                    height=150,
                    placeholder="E.g., 'Need to standardize date formats across all date columns', 'Must remove sensitive PII columns', etc.",
                    key="text_area_requirements",
                    value=st.session_state.user_requirements or ""
                )
                if client_requirements:
                    st.session_state.user_requirements = client_requirements
            
            with req_tab2:
                # File upload with explicit upload button
                st.markdown("**Supported formats:** .txt, .pdf, .docx")
                uploaded_file = st.file_uploader(
                    "Upload requirements file",
                    type=["txt", "pdf", "docx"],
                    help="Upload your requirements as a text, PDF, or Word document"
                )
                
                if uploaded_file:
                    # Create two columns for file info and upload button
                    file_col1, file_col2 = st.columns([3, 1])
                    
                    with file_col1:
                        st.info(f"📄 File: {uploaded_file.name} ({uploaded_file.size / 1024:.1f} KB)")
                    
                    with file_col2:
                        if st.button("⬆️ Upload & Extract", key="upload_file_button"):
                            with st.spinner("🔄 Extracting text..."):
                                extracted_text = extract_text_from_file(uploaded_file)
                                if extracted_text:
                                    st.session_state.user_requirements = extracted_text
                                    st.success(f"✅ Extracted {len(extracted_text)} characters")
                                    client_requirements = extracted_text
                                    st.rerun()
                                else:
                                    st.warning("⚠️ Could not extract text from file")
                    
                    # Display extracted text if available
                    if st.session_state.user_requirements:
                        with st.expander("👁️ View Extracted Text"):
                            st.text(st.session_state.user_requirements[:500] + "..." if len(st.session_state.user_requirements) > 500 else st.session_state.user_requirements)
                        client_requirements = st.session_state.user_requirements
            
            with req_tab3:
                # Combined: Text area + File
                st.markdown("**Combine multiple sources:**")
                col_text, col_file = st.columns(2)
                
                with col_text:
                    text_input = st.text_area(
                        "Text requirements",
                        height=100,
                        placeholder="Enter text here...",
                        key="combined_text_requirements"
                    )
                
                with col_file:
                    uploaded_file_combined = st.file_uploader(
                        "Upload file",
                        type=["txt", "pdf", "docx"],
                        key="combined_file_upload"
                    )
                    
                    if uploaded_file_combined:
                        if st.button("⬆️ Upload & Extract", key="upload_combined_button"):
                            with st.spinner("🔄 Extracting text..."):
                                extracted_text = extract_text_from_file(uploaded_file_combined)
                                if extracted_text:
                                    combined_requirements = text_input + "\n" + extracted_text if text_input else extracted_text
                                    st.session_state.user_requirements = combined_requirements
                                    st.success(f"✅ Combined and extracted {len(combined_requirements)} characters")
                                    client_requirements = combined_requirements
                                    st.rerun()
                                else:
                                    st.warning("⚠️ Could not extract text from file")
                
                # Use combined requirements if available
                if not text_input and st.session_state.user_requirements:
                    client_requirements = st.session_state.user_requirements
                elif text_input:
                    client_requirements = text_input
            
            # Show requirements summary
            if client_requirements and client_requirements.strip():
                st.success(f"✅ Requirements added ({len(client_requirements)} characters)")
                with st.expander("📋 Preview Requirements"):
                    st.text(client_requirements[:300] + "..." if len(client_requirements) > 300 else client_requirements)
            elif st.session_state.user_requirements and st.session_state.user_requirements.strip():
                st.success(f"✅ Requirements uploaded ({len(st.session_state.user_requirements)} characters)")
                client_requirements = st.session_state.user_requirements
                with st.expander("📋 Preview Requirements"):
                    st.text(st.session_state.user_requirements[:300] + "..." if len(st.session_state.user_requirements) > 300 else st.session_state.user_requirements)
            else:
                st.info("📝 No requirements provided - will generate general best practices")
        else:
            st.info("📝 No custom requirements - will generate general best practices")
            st.session_state.user_requirements = None
    
    st.divider()
    
    # Display selected files summary
    st.markdown("### 📊 Selected Configuration")
    
    config_col1, config_col2, config_col3 = st.columns(3)
    
    with config_col1:
        st.markdown(f"""
        <div class="metric-card">
            <h3>Comprehensive Metadata</h3>
            <div class="value" style="font-size: 0.9rem;">{selected_metadata}</div>
        </div>
        """, unsafe_allow_html=True)
    
    with config_col2:
        st.markdown(f"""
        <div class="metric-card">
            <h3>AI Analysis Results</h3>
            <div class="value" style="font-size: 0.9rem;">{selected_ai_analysis if use_ai_analysis and selected_ai_analysis else '❌ Not included'}</div>
        </div>
        """, unsafe_allow_html=True)
    
    with config_col3:
        st.markdown(f"""
        <div class="metric-card">
            <h3>User Requirements</h3>
            <div class="value" style="font-size: 0.9rem;">{'✅ Added' if use_client_requirements and client_requirements else '❌ Not provided'}</div>
        </div>
        """, unsafe_allow_html=True)
    
    st.divider()
    
    # Generate button
    st.markdown("### 🚀 Generate Recommendations")
    
    col_btn1, col_btn2, col_btn3 = st.columns([1, 2, 1])
    
    with col_btn2:
        generate_button = st.button(
            "🔮 Generate ADQA Analysis (Quality-Aware + Type Intelligence)",
            use_container_width=True,
            type="primary",
            help="Combine AI quality insights with metadata for intelligent recommendations"
        )
    
    if generate_button:
        config_desc = "metadata"
        if use_ai_analysis and selected_ai_analysis:
            config_desc += " + AI quality insights"
        if use_client_requirements and client_requirements:
            config_desc += " + user requirements"
        
        with st.spinner(f"🔄 Analyzing {config_desc} and generating intelligent recommendations... (60-90 seconds)"):
            try:
                # Prepare query parameters
                params = {
                    "metadata_json_path": metadata_json_path
                }
                
                # Add AI analysis path if selected
                if use_ai_analysis and ai_analysis_json_path:
                    params["ai_analysis_json_path"] = ai_analysis_json_path
                
                # Make the request
                if use_client_requirements and client_requirements:
                    # Send requirements as form data
                    response = requests.post(
                        f"{BACKEND_URL}/rag-analysis",
                        params=params,
                        data={"requirements": client_requirements},
                        timeout=300  # 5 minutes timeout
                    )
                else:
                    response = requests.post(
                        f"{BACKEND_URL}/rag-analysis",
                        params=params,
                        timeout=300
                    )
                
                if response.status_code == 200:
                    result = response.json()
                    
                    if result.get("success"):
                        insights_used = []
                        if use_ai_analysis and selected_ai_analysis:
                            insights_used.append("AI quality insights")
                        insights_used.append("comprehensive metadata")
                        if use_client_requirements and client_requirements:
                            insights_used.append("user requirements")
                        
                        insights_text = " + ".join(insights_used)
                        
                        st.success(f"✅ ADQA Analysis completed using {insights_text}!")
                        
                        # Display saved filename
                        saved_filename = result.get("filename", "recommendations.json")
                        st.info(f"💾 **Saved to:** `final_recommendations/{saved_filename}`")
                        
                        # Parse and display recommendations
                        try:
                            json_content = result.get("updated_json", "")
                            if isinstance(json_content, str):
                                recommendations = json.loads(json_content)
                            else:
                                recommendations = json_content
                            
                            # Display multi-agent banner if applicable
                            multi_agent_metadata = recommendations.get('multi_agent_metadata', {})
                            if multi_agent_metadata.get('validation_enabled', False):
                                st.markdown("""
                                <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); 
                                            padding: 20px; border-radius: 10px; margin: 10px 0; 
                                            border-left: 5px solid #ffd700;">
                                    <h3 style="color: white; margin: 0;">🤖 Multi-Agent System Active</h3>
                                    <p style="color: #e0e0e0; margin: 5px 0;">
                                        ✅ Code Validated • 📊 Quality Predicted • 🔄 Auto-Retry Enabled
                                    </p>
                                </div>
                                """, unsafe_allow_html=True)
                            
                            # Detect dataset type: database vs single-table
                            dataset_type = recommendations.get('dataset_type', 'single_table')
                            is_database = dataset_type == 'database'
                            
                            # Display recommendations
                            st.markdown("### 💡 Recommendations")
                            
                            if is_database:
                                # DATABASE RECOMMENDATIONS - Grouped by table
                                recommendations_by_table = recommendations.get('recommendations_by_table', {})
                                total_tables = recommendations.get('total_tables', len(recommendations_by_table))
                                database_name = recommendations.get('database_name', 'Database')
                                
                                if recommendations_by_table:
                                    st.info(f"🗄️ **Database**: {database_name} | **Tables**: {total_tables} | **Recommendations**: {sum(len(cols) for cols in recommendations_by_table.values())}")
                                    
                                    for table_name, table_recs in recommendations_by_table.items():
                                        with st.expander(f"🗂️ **Table: {table_name}** ({len(table_recs)} recommendations)", expanded=False):
                                            # Table summary stats
                                            valid_count = sum(1 for r in table_recs.values() if r.get('validation_status', {}).get('valid', False))
                                            safe_count = sum(1 for r in table_recs.values() if r.get('validation_status', {}).get('safe_to_execute', False))
                                            
                                            col_t1, col_t2, col_t3 = st.columns(3)
                                            with col_t1:
                                                st.metric("Total Recommendations", len(table_recs))
                                            with col_t2:
                                                st.metric("Valid Code", f"{valid_count}/{len(table_recs)}")
                                            with col_t3:
                                                st.metric("Safe to Execute", f"{safe_count}/{len(table_recs)}")
                                            
                                            st.markdown("---")
                                            
                                            # Display each column recommendation
                                            for col_name, col_rec in table_recs.items():
                                                validation_status = col_rec.get('validation_status', {})
                                                quality_pred = col_rec.get('quality_prediction', {})
                                                
                                                # Color-code by validation status
                                                status_emoji = "✅" if validation_status.get('valid') else "❌"
                                                risk_level = quality_pred.get('risk_level', 'unknown')
                                                risk_emoji = {"low": "🟢", "medium": "🟡", "high": "🔴"}.get(risk_level, "⚪")
                                                
                                                with st.expander(f"{status_emoji} {risk_emoji} **{col_name}** ({col_rec.get('type', 'N/A')})", expanded=False):
                                                    st.markdown(f"**📌 Table**: `{table_name}`")
                                                    st.markdown(f"**📊 Column**: `{col_name}`")
                                                    st.markdown(f"**🔧 Action Type**: `{col_rec.get('type', 'N/A')}`")
                                                    st.markdown(f"**📈 Data Type**: `{col_rec.get('data_type', 'N/A')}`")
                                                    st.markdown(f"**💡 Reason**: {col_rec.get('reason', 'N/A')}")
                                                    
                                                    # Validation status
                                                    if validation_status.get('valid'):
                                                        st.success("✅ Code validated successfully")
                                                    else:
                                                        st.error(f"❌ Validation failed")
                                                        if validation_status.get('errors'):
                                                            with st.expander("🔍 Validation Errors"):
                                                                for err in validation_status['errors']:
                                                                    st.error(err)
                                                    
                                                    # Quality prediction
                                                    if quality_pred:
                                                        quality_delta = quality_pred.get('quality_improvement_delta', 0)
                                                        st.markdown(f"**📊 Quality Impact**: {quality_delta:+.2f} points | **Risk**: {risk_level}")
                                                    
                                                    # Code example
                                                    if col_rec.get('code_example'):
                                                        st.markdown("**💻 Code Example:**")
                                                        st.code(col_rec.get('code_example'), language="python")
                                                    
                                                    # Expected outcome
                                                    if col_rec.get('expected_outcome'):
                                                        st.markdown(f"**🎯 Expected Outcome**: {col_rec.get('expected_outcome')}")
                                else:
                                    st.info("No recommendations generated for database tables")
                            
                            else:
                                # SINGLE-TABLE RECOMMENDATIONS (CSV/Excel) - Existing logic
                                rec_dict = recommendations.get('recommendations', {})
                                if rec_dict:
                                    for col_name, col_rec in rec_dict.items():
                                        with st.expander(f"📋 {col_name}", expanded=False):
                                            st.markdown(f"**Type:** `{col_rec.get('type', 'N/A')}`")
                                            st.markdown(f"**Reason:** {col_rec.get('reason', 'N/A')}`")
                                            
                                            if col_rec.get('code_example'):
                                                st.markdown("**Code Example:**")
                                                st.code(col_rec.get('code_example'), language="python")
                                            
                                            if col_rec.get('expected_outcome'):
                                                st.markdown(f"**Expected Outcome:** {col_rec.get('expected_outcome')}")
                                else:
                                    st.info("No recommendations generated")
                            
                            # Download JSON
                            json_str = json.dumps(recommendations, indent=2, ensure_ascii=False)
                            st.download_button(
                                label="⬇️ Download Recommendations JSON",
                                data=json_str,
                                file_name=f"recommendations_{Path(metadata_json_path).stem}.json",
                                mime="application/json",
                                use_container_width=True
                            )
                        
                        except Exception as e:
                            st.warning(f"Could not fully parse recommendations: {e}")
                            # Display raw JSON for debugging
                            st.code(result.get("updated_json", ""), language="json")
                    else:
                        error_msg = result.get("error", "Unknown error")
                        st.error(f"❌ Analysis failed: {error_msg}")
                        if result.get("traceback"):
                            with st.expander("🔍 Traceback"):
                                st.code(result.get("traceback"))
                else:
                    st.error(f"❌ Backend error: {response.status_code}")
                    st.code(response.text[:500])
            
            except requests.exceptions.Timeout:
                st.error("❌ Request timed out. Analysis is taking longer than expected. Please try again.")
            except requests.exceptions.ConnectionError:
                st.error("❌ Failed to connect to backend. Make sure the backend server is running.")
            except Exception as e:
                st.error(f"❌ Error during analysis: {str(e)}")
                with st.expander("🔍 Technical Details"):
                    import traceback
                    st.code(traceback.format_exc())
