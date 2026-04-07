"""
View Reports Page
"""
import streamlit as st
from pathlib import Path
from services import APIClient
from components.dataset_selector import render_dataset_selector


def render_reports_page(api_client: APIClient):
    """Render the profiling reports page"""
    st.markdown("## 📊 Generate Profiling Reports")
    
    st.markdown("""
    <div class="info-box">
        📊 Select a dataset to generate comprehensive profiling report with HTML visualization and JSON details.
    </div>
    """, unsafe_allow_html=True)
    
    try:
        # Get datasets
        datasets_response = api_client.get_datasets()
        datasets = datasets_response.get('datasets', [])
        
        # Render dataset selector
        selected_dataset = render_dataset_selector(
            datasets=datasets,
            filter_transformations=True,
            label="Choose dataset for profiling:"
        )
        
        if selected_dataset:
            selected_name = selected_dataset.get('name')
            file_type = selected_dataset.get('type', '')
            is_database = file_type == 'sqlite_db'
            
            # DEBUG: Show file type detection
            st.info(f"🔍 **Detected File Type:** `{file_type}` | **Is Database:** `{is_database}`")
            
            st.divider()
            
            # Set default report options (no user choice needed)
            minimal_report = False  # Always generate full report
            explorative = True      # Always include correlations
            
            # Display different UI based on file type
            if is_database:
                st.markdown("""
                <div class="info-box">
                    <strong>📊 Database Profiling</strong><br>
                    This will profile ALL tables in the database sequentially.<br>
                    Each table will be analyzed individually and results merged into one JSON file.
                </div>
                """, unsafe_allow_html=True)
            
            # Generate report button
            button_label = "📊 Generate Database Profile Report" if is_database else "📊 Generate Profiling Report"
            
            if st.button(button_label, type="primary", use_container_width=True):
                spinner_msg = "🔄 Profiling all database tables sequentially... This may take several minutes." if is_database else "🔄 Generating comprehensive profiling report... This may take a moment."
                
                with st.spinner(spinner_msg):
                    try:
                        if is_database:
                            # Call database profiling endpoint
                            result = api_client.profile_database(
                                dataset_name=selected_name,
                                minimal=minimal_report,
                                explorative=explorative
                            )
                            
                            # Display database profiling results
                            st.success(f"✅ Database profiling complete!")
                            
                            st.markdown("### 📊 Profiling Summary")
                            
                            col1, col2, col3, col4 = st.columns(4)
                            
                            with col1:
                                st.metric("Total Tables", result.get('total_tables', 0))
                            with col2:
                                st.metric("✅ Profiled", result.get('profiled_count', 0))
                            with col3:
                                st.metric("❌ Failed", result.get('failed_count', 0))
                            with col4:
                                output_file = result.get('output_file', 'N/A')
                                st.metric("Output File", "✅")
                            
                            # Show profiled tables
                            if result.get('profiled_tables'):
                                st.markdown("#### ✅ Successfully Profiled Tables")
                                profiled_tables = result.get('profiled_tables', [])
                                st.success(f"**{len(profiled_tables)} tables:** {', '.join(profiled_tables)}")
                            
                            # Show failed tables
                            if result.get('failed_tables'):
                                st.markdown("#### ❌ Failed Tables")
                                for failure in result.get('failed_tables', []):
                                    with st.expander(f"⚠️ {failure.get('table', 'Unknown')}"):
                                        st.error(f"**Reason:** {failure.get('reason', 'Unknown error')}")
                                        if 'traceback' in failure:
                                            st.code(failure['traceback'])
                            
                            st.divider()
                            
                            # Success message with file location
                            output_path = result.get('output_path', f"report_results/{output_file}")
                            html_report_dir = result.get('html_report_dir', '')
                            html_master_file = result.get('html_master_file', 'index.html')
                            
                            # DEBUG: Show what we received
                            st.write("🔍 **Debug Info:**")
                            st.write(f"- html_report_dir: `{html_report_dir}`")
                            st.write(f"- html_master_file: `{html_master_file}`")
                            st.write(f"- Result keys: {list(result.keys())}")
                            
                            st.markdown(f"""
                            <div class="success-box">
                                <strong>📄 JSON Report saved to:</strong><br>
                                <code>{output_path}</code><br><br>
                                <strong>📊 Report includes:</strong> Sequential profiling of all database tables<br>
                                <strong>Format:</strong> JSON with merged results from all tables
                            </div>
                            """, unsafe_allow_html=True)
                            
                            # HTML Report - View in Browser
                            if html_report_dir:
                                st.markdown("### 📊 HTML Report")
                                
                                # Construct the URL to view the master HTML report
                                html_view_url = f"{api_client.base_url}/view-db-report/{selected_name}/index.html"
                                
                                col_btn1, col_btn2 = st.columns(2)
                                
                                with col_btn1:
                                    st.markdown(f"""
                                    <a href="{html_view_url}" target="_blank" style="
                                        display: inline-block;
                                        padding: 0.75rem 1.5rem;
                                        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                                        color: white;
                                        text-decoration: none;
                                        border-radius: 8px;
                                        font-weight: 600;
                                        text-align: center;
                                        width: 100%;
                                        transition: transform 0.2s;
                                    ">
                                        🔗 Open Master HTML Report in New Tab
                                    </a>
                                    """, unsafe_allow_html=True)
                                
                                with col_btn2:
                                    st.info(f"� Contains {result.get('profiled_count', 0)} table reports with clickable links")
                                
                                st.success("✅ Click the button above to view the interactive master report. Each table card will open its detailed report in a new tab!")
                            else:
                                st.warning("💡 No HTML report directory returned from backend")
                                st.write("This might mean HTML generation failed or wasn't triggered.")
                        
                        else:
                            # CSV/Excel profiling (original logic preserved)
                            # Generate and save report
                            save_result = api_client.save_profiling_report(
                                dataset_name=selected_name,
                                minimal=minimal_report,
                                explorative=explorative
                            )
                            
                            saved_file = save_result.get('filename', 'report.json')
                            
                            st.success(f"✅ Profiling report generated and saved successfully!")
                            
                            # Get HTML report URL
                            html_url = api_client.generate_profile_html(
                                dataset_name=selected_name,
                                minimal=minimal_report,
                                explorative=explorative
                            )
                            
                            # HTML Report - Open in new tab
                            st.markdown("### 📊 HTML Report")
                            
                            col1, col2 = st.columns(2)
                            
                            with col1:
                                st.markdown(f"""
                                <a href="{html_url}" target="_blank" style="
                                    display: inline-block;
                                    padding: 0.75rem 1.5rem;
                                    background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                                    color: white;
                                    text-decoration: none;
                                    border-radius: 8px;
                                    font-weight: 600;
                                    text-align: center;
                                    width: 100%;
                                    transition: transform 0.2s;
                                ">
                                    🔗 Open HTML Report in New Tab
                                </a>
                                """, unsafe_allow_html=True)
                            
                            with col2:
                                st.info("📊 Interactive visualization with detailed analysis")
                            
                            st.divider()
                            
                            # JSON Report info
                            st.markdown("### 📄 JSON Report")
                            st.markdown(f"""
                            <div class="success-box">
                                <strong>Report saved to:</strong><br>
                                <code>{saved_file}</code>
                            </div>
                            """, unsafe_allow_html=True)
                    
                    except Exception as e:
                        st.error(f"❌ Error generating report: {str(e)}")
                        st.exception(e)
    
    except Exception as e:
        st.error(f"❌ Error loading datasets: {str(e)}")
        st.exception(e)
