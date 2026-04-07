"""
Relational Database Features Page
Multi-table analysis and cleaning interface.

This is an ENHANCEMENT page that adds multi-table capabilities to the UI.
"""
import streamlit as st
import pandas as pd
from typing import Dict, Any, Optional
from utils.file_helpers import format_file_list, extract_filename_from_option
import json


def render_relational_page(api_client):
    """
    Render the relational database features page.
    
    Args:
        api_client: API client instance for backend communication
    """
    st.title("🔗 Multi-Table Database Operations")
    st.markdown("""
    **Analyze and clean SQLite databases with multiple related tables**
    
    Features:
    - 📊 Schema extraction (PKs, FKs, dependencies)
    - ✅ Constraint validation (integrity checks)
    - 🔄 Multi-table profiling and analysis
    - 📦 Enhanced exports (Excel, SQLite, ZIP)
    """)
    
    # Step 1: Dataset Selection
    st.header("1️⃣ Select Database")
    
    try:
        # Get list of available databases
        datasets_response = api_client.get("/datasets")
        
        if datasets_response.get("success"):
            all_datasets = datasets_response.get("datasets", [])
            
            # Filter for database files (.db, .sqlite, .sqlite3)
            db_files = [
                dataset for dataset in all_datasets
                if dataset.get("filename", "").lower().endswith(('.db', '.sqlite', '.sqlite3'))
            ]
            
            if not db_files:
                st.warning("⚠️ No SQLite database files found. Please upload a database file first.")
                st.info("""
                **To upload a database:**
                1. Go to **📤 Upload Dataset** page
                2. Upload a `.db`, `.sqlite`, or `.sqlite3` file
                3. Return to this page
                """)
                return
            
            # Sort by upload date (newest first) and format display
            db_files_sorted = sorted(
                db_files,
                key=lambda x: x.get('upload_date', ''),
                reverse=True
            )
            
            db_options = []
            for idx, dataset in enumerate(db_files_sorted):
                filename = dataset["filename"]
                size_mb = dataset.get('size_mb', 0)
                
                # Add NEW badge ONLY for the first file (newest)
                if idx == 0 and len(db_files_sorted) > 1:
                    label = f"🗄️ Database | 🆕 NEW | {filename} ({size_mb:.2f} MB)"
                else:
                    label = f"🗄️ Database | {filename} ({size_mb:.2f} MB)"
                db_options.append((label, filename))
            
            selected_db_display = st.selectbox(
                "Select SQLite Database:",
                options=[opt[0] for opt in db_options],
                help="Select a database file to analyze (🆕 NEW = most recent)"
            )
            
            # Extract original filename from formatted display
            selected_db = next(opt[1] for opt in db_options if opt[0] == selected_db_display)
            
            if not selected_db:
                return
            
        else:
            st.error("❌ Failed to load datasets")
            return
    
    except Exception as e:
        st.error(f"❌ Error loading datasets: {e}")
        st.exception(e)
        return
    
    # Tabs for different operations
    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "📊 Schema Overview",
        "✅ Validation",
        "🔍 Multi-Table Analysis",
        "🤖 AI Recommendations",
        "📦 Export"
    ])
    
    # ==================== TAB 1: Schema Overview ====================
    with tab1:
        render_schema_tab(api_client, selected_db)
    
    # ==================== TAB 2: Validation ====================
    with tab2:
        render_validation_tab(api_client, selected_db)
    
    # ==================== TAB 3: Multi-Table Analysis ====================
    with tab3:
        render_analysis_tab(api_client, selected_db)
    
    # ==================== TAB 4: AI Recommendations ====================
    with tab4:
        render_recommendations_tab(api_client, selected_db)
    
    # ==================== TAB 5: Export ====================
    with tab5:
        render_export_tab(api_client, selected_db)


def render_schema_tab(api_client, dataset_name: str):
    """Render schema extraction and overview tab"""
    st.subheader("📊 Database Schema")
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("🔍 Extract Full Schema", use_container_width=True):
            with st.spinner("Extracting schema..."):
                try:
                    response = api_client.get(
                        "/relational/schema/extract",
                        params={"dataset_name": dataset_name}
                    )
                    
                    if response.get("success"):
                        st.session_state['schema_data'] = response.get("schema")
                        st.success("✅ Schema extracted successfully!")
                    else:
                        st.error(f"❌ Error: {response.get('error', 'Unknown error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {e}")
    
    with col2:
        if st.button("📋 Get Quick Summary", use_container_width=True):
            with st.spinner("Loading summary..."):
                try:
                    response = api_client.get(
                        "/relational/schema/summary",
                        params={"dataset_name": dataset_name}
                    )
                    
                    if response.get("success"):
                        st.session_state['schema_summary'] = response.get("summary")
                        st.success("✅ Summary loaded!")
                    else:
                        st.error(f"❌ Error: {response.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {e}")
    
    # Display summary if available
    if 'schema_summary' in st.session_state:
        summary = st.session_state['schema_summary']
        
        st.markdown("### 📊 Database Statistics")
        
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Total Tables", summary.get('total_tables', 0))
        with col2:
            st.metric("Total Columns", summary.get('total_columns', 0))
        with col3:
            st.metric("Total Rows", summary.get('total_rows', 0))
        with col4:
            st.metric("Foreign Keys", summary.get('total_foreign_keys', 0))
        
        # Recommended cleaning order
        if 'recommended_cleaning_order' in summary:
            st.markdown("### 🔄 Recommended Processing Order")
            st.info(" → ".join(summary['recommended_cleaning_order']))
        
        # Tables with relationships
        if summary.get('tables_with_foreign_keys'):
            st.markdown("### 🔗 Tables with Foreign Keys")
            st.write(", ".join(summary['tables_with_foreign_keys']))
        
        # Composite keys
        if summary.get('composite_keys'):
            st.markdown("### 🔑 Composite Primary Keys")
            for table, keys in summary['composite_keys'].items():
                st.write(f"**{table}**: {', '.join(keys)}")
    
    # Display full schema if available
    if 'schema_data' in st.session_state:
        schema = st.session_state['schema_data']
        
        st.markdown("### 📋 Detailed Schema")
        
        if 'tables' in schema:
            for table_name, table_info in schema['tables'].items():
                with st.expander(f"📁 {table_name} ({table_info.get('row_count', 0)} rows)"):
                    # Display columns
                    if 'columns' in table_info:
                        st.markdown("**Columns:**")
                        cols_df = pd.DataFrame(table_info['columns'])
                        st.dataframe(cols_df, use_container_width=True)
                    
                    # Display PKs
                    if table_info.get('primary_keys'):
                        st.markdown(f"**Primary Keys:** {', '.join(table_info['primary_keys'])}")
                    
                    # Display FKs
                    if table_info.get('foreign_keys'):
                        st.markdown("**Foreign Keys:**")
                        for fk in table_info['foreign_keys']:
                            st.write(f"- {fk['from_column']} → {fk['to_table']}.{fk['to_column']}")


def render_validation_tab(api_client, dataset_name: str):
    """Render constraint validation tab"""
    st.subheader("✅ Constraint Validation")
    
    if st.button("🔍 Validate Database Integrity", use_container_width=True):
        with st.spinner("Running validation checks..."):
            try:
                response = api_client.post(
                    "/relational/validate/integrity",
                    params={"dataset_name": dataset_name}
                )
                
                if response.get("success"):
                    st.session_state['validation_data'] = response.get("validation")
                    st.success("✅ Validation complete!")
                else:
                    st.error(f"❌ Error: {response.get('error')}")
            
            except Exception as e:
                st.error(f"❌ Error: {e}")
    
    # Display validation results
    if 'validation_data' in st.session_state:
        validation = st.session_state['validation_data']
        summary = validation.get('summary', {})
        
        st.markdown("### 📊 Validation Summary")
        
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Total Tables", summary.get('total_tables', 0))
        with col2:
            st.metric(
                "Valid Tables",
                summary.get('valid_tables_count', 0),
                delta=None if summary.get('database_has_integrity_issues') else "All Valid"
            )
        with col3:
            st.metric(
                "Total Violations",
                summary.get('total_violations', 0),
                delta="Issues Found" if summary.get('total_violations', 0) > 0 else None
            )
        
        # Violation breakdown
        if summary.get('total_violations', 0) > 0:
            st.markdown("### ⚠️ Violations by Type")
            
            violations_by_type = summary.get('violations_by_type', {})
            violations_by_severity = summary.get('violations_by_severity', {})
            
            col1, col2 = st.columns(2)
            
            with col1:
                st.markdown("**By Type:**")
                for vtype, count in violations_by_type.items():
                    if count > 0:
                        st.write(f"- {vtype}: {count}")
            
            with col2:
                st.markdown("**By Severity:**")
                for severity, count in violations_by_severity.items():
                    if count > 0:
                        st.write(f"- {severity.upper()}: {count}")
        
        # Table-level details
        st.markdown("### 📋 Table Validation Reports")
        
        table_reports = validation.get('table_reports', {})
        for table_name, report in table_reports.items():
            is_valid = report.get('is_valid', False)
            violation_count = report.get('violation_count', 0)
            
            icon = "✅" if is_valid else "❌"
            with st.expander(f"{icon} {table_name} ({violation_count} violations)"):
                if is_valid:
                    st.success(f"Table '{table_name}' passed all validation checks")
                else:
                    st.warning(f"Found {violation_count} constraint violations")
                    
                    for violation in report.get('violations', []):
                        st.markdown(f"""
                        **{violation['constraint_type']}** ({violation['severity']})
                        - Column: `{violation['column']}`
                        - Count: {violation['violation_count']}
                        """)


def render_analysis_tab(api_client, dataset_name: str):
    """Render multi-table analysis tab"""
    st.subheader("🔍 Multi-Table Analysis")
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("📊 Profile All Tables", use_container_width=True):
            with st.spinner("Profiling all tables..."):
                try:
                    response = api_client.post(
                        "/relational/profile/all-tables",
                        params={"dataset_name": dataset_name, "minimal": True}
                    )
                    
                    if response.get("success"):
                        st.session_state['profiling_results'] = response.get("profiling_results")
                        st.success("✅ Profiling complete!")
                    else:
                        st.error(f"❌ Error: {response.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {e}")
    
    with col2:
        if st.button("🤖 Analyze All Tables (AI)", use_container_width=True):
            with st.spinner("Running AI analysis on all tables..."):
                try:
                    response = api_client.post(
                        "/relational/analyze/all-tables",
                        params={"dataset_name": dataset_name}
                    )
                    
                    if response.get("success"):
                        st.session_state['analysis_results'] = response.get("analysis_results")
                        st.success("✅ AI analysis complete!")
                    else:
                        st.error(f"❌ Error: {response.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {e}")
    
    # Display results
    if 'profiling_results' in st.session_state:
        st.markdown("### 📊 Profiling Results")
        results = st.session_state['profiling_results']
        
        for table_name, result in results.items():
            status = result.get('status')
            icon = "✅" if status == "success" else "❌"
            
            with st.expander(f"{icon} {table_name}"):
                if status == "success":
                    summary = result.get('summary', {})
                    st.json(summary)
                else:
                    st.error(f"Error: {result.get('error', 'Unknown error')}")


def render_recommendations_tab(api_client, dataset_name: str):
    """Render AI recommendations tab"""
    st.subheader("🤖 Multi-Table Recommendations")
    
    include_context = st.checkbox(
        "Include relational context (FK/PK information)",
        value=True
    )
    
    if st.button("Generate Recommendations", use_container_width=True):
        with st.spinner("Generating multi-table recommendations..."):
            try:
                response = api_client.post(
                    "/relational/recommendations/multi-table",
                    params={
                        "dataset_name": dataset_name,
                        "include_relational_context": include_context
                    }
                )
                
                if response.get("success"):
                    st.session_state['recommendations'] = response.get("recommendations")
                    st.success("✅ Recommendations generated!")
                else:
                    st.error(f"❌ Error: {response.get('error')}")
            
            except Exception as e:
                st.error(f"❌ Error: {e}")
    
    # Display recommendations
    if 'recommendations' in st.session_state:
        recs = st.session_state['recommendations']
        
        if 'cleaning_order' in recs:
            st.info(f"🔄 **Recommended Order:** {' → '.join(recs['cleaning_order'])}")
        
        st.markdown("### 📋 Table Recommendations")
        
        table_recs = recs.get('table_recommendations', {})
        for table_name, rec in table_recs.items():
            with st.expander(f"📁 {table_name}"):
                st.json(rec)


def render_export_tab(api_client, dataset_name: str):
    """Render export options tab"""
    st.subheader("📦 Export Cleaned Data")
    
    st.markdown("Choose export format:")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("### 📄 Individual Formats")
        
        if st.button("Export as CSV Files", use_container_width=True):
            with st.spinner("Exporting to CSV..."):
                try:
                    response = api_client.post(
                        "/relational/export/csv",
                        params={"dataset_name": dataset_name}
                    )
                    
                    if response.get("success"):
                        st.success("✅ Exported to CSV!")
                        st.json(response.get("export_result"))
                    else:
                        st.error(f"❌ Error: {response.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {e}")
        
        if st.button("Export as Excel (Multi-Sheet)", use_container_width=True):
            with st.spinner("Exporting to Excel..."):
                try:
                    response = api_client.post(
                        "/relational/export/excel",
                        params={"dataset_name": dataset_name}
                    )
                    
                    if response.get("success"):
                        st.success("✅ Exported to Excel!")
                        st.json(response.get("export_result"))
                    else:
                        st.error(f"❌ Error: {response.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {e}")
        
        if st.button("Export as SQLite Database", use_container_width=True):
            with st.spinner("Exporting to SQLite..."):
                try:
                    response = api_client.post(
                        "/relational/export/sqlite",
                        params={"dataset_name": dataset_name}
                    )
                    
                    if response.get("success"):
                        st.success("✅ Exported to SQLite!")
                        st.json(response.get("export_result"))
                    else:
                        st.error(f"❌ Error: {response.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {e}")
    
    with col2:
        st.markdown("### 📦 ZIP Bundle")
        
        include_csv = st.checkbox("Include CSV files", value=True)
        include_excel = st.checkbox("Include Excel file", value=True)
        include_sqlite = st.checkbox("Include SQLite database", value=True)
        
        if st.button("Create ZIP Bundle", use_container_width=True):
            with st.spinner("Creating ZIP bundle..."):
                try:
                    response = api_client.post(
                        "/relational/export/zip",
                        params={
                            "dataset_name": dataset_name,
                            "include_csv": include_csv,
                            "include_excel": include_excel,
                            "include_sqlite": include_sqlite
                        }
                    )
                    
                    if response.get("success"):
                        st.success("✅ ZIP bundle created!")
                        result = response.get("export_result", {})
                        st.info(f"📦 File: {result.get('output_path')}")
                        st.info(f"📊 Size: {result.get('file_size_bytes', 0):,} bytes")
                    else:
                        st.error(f"❌ Error: {response.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {e}")
