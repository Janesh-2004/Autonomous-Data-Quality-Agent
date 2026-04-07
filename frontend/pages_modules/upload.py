"""
Upload Dataset Page
"""
import streamlit as st
import tempfile
from pathlib import Path
from typing import Optional
from services import APIClient


def render_upload_page(api_client: APIClient):
    """Render the dataset upload page with tab-based UI"""
    st.markdown("## 📤 Upload or Connect to Dataset")
    
    st.markdown("""
    <div class="info-box">
        📁 Upload a file or connect to an external database to get started with data analysis and transformation.
    </div>
    """, unsafe_allow_html=True)
    
    # Create tabs for different upload methods
    tab1, tab2 = st.tabs(["📤 Upload File", "🔌 Connect to Database"])
    
    with tab1:
        _render_file_upload_tab(api_client)
    
    with tab2:
        _render_database_connection_tab(api_client)


def _render_file_upload_tab(api_client: APIClient):
    """Render the file upload tab (original functionality)"""
    
    # Initialize session state for upload results
    if 'uploaded_db_info' not in st.session_state:
        st.session_state.uploaded_db_info = None
    if 'schema_extracted' not in st.session_state:
        st.session_state.schema_extracted = False
    
    # If we have a previously uploaded database, show the database section
    if st.session_state.uploaded_db_info:
        _show_database_section(api_client, st.session_state.uploaded_db_info)
        
        # Add button to upload a new file
        st.markdown("---")
        if st.button("📤 Upload Another Dataset", use_container_width=True):
            st.session_state.uploaded_db_info = None
            st.session_state.schema_extracted = False
            st.rerun()
        return
    
    # Regular file upload section
    uploaded_file = st.file_uploader(
        "Choose a file (CSV, Excel, or SQLite Database)",
        type=["csv", "xlsx", "xls", "db", "sqlite", "sqlite3"],
        help="Supported formats: CSV, XLSX, XLS, DB, SQLITE, SQLITE3"
    )

    # State for table selection (for SQLite DBs)
    if 'table_selection' not in st.session_state:
        st.session_state.table_selection = None
    if 'table_options' not in st.session_state:
        st.session_state.table_options = None
    if 'db_temp_path' not in st.session_state:
        st.session_state.db_temp_path = None

    if uploaded_file:
        suffix = Path(uploaded_file.name).suffix.lower()
        if suffix in ['.db', '.sqlite', '.sqlite3']:
            # Save uploaded file to temp location for table inspection
            if not st.session_state.db_temp_path:
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(uploaded_file.getbuffer())
                    st.session_state.db_temp_path = tmp.name
            import sqlite3
            try:
                conn = sqlite3.connect(st.session_state.db_temp_path)
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
                tables = [row[0] for row in cursor.fetchall()]
                conn.close()
                st.session_state.table_options = tables
            except Exception as e:
                st.error(f"Could not read tables from database: {e}")
                st.session_state.table_options = []
            # Only one action enabled at a time
            st.markdown("### Choose an action:")
            action = st.radio("Select what you want to do:", ["Upload selected tables as DB", "Run SQL query and save as CSV"], key="db_action_radio")

            if action == "Upload selected tables as DB":
                st.markdown("#### ✅ Select Tables to Upload")
                if 'table_checkbox_states' not in st.session_state or st.session_state.table_options != st.session_state.get('table_checkbox_options_snapshot'):
                    st.session_state.table_checkbox_states = {t: False for t in (st.session_state.table_options or [])}
                    st.session_state.table_checkbox_options_snapshot = list(st.session_state.table_options or [])
                
                # Add Select All checkbox with callback
                def toggle_file_select_all():
                    """Callback to update all table selections for file upload"""
                    select_all_state = st.session_state.select_all_tables_widget
                    # Get tables from session state to avoid scope issues
                    current_tables = st.session_state.get('table_options', []) or []
                    for table in current_tables:
                        # Update both the state dict AND the widget keys
                        st.session_state.table_checkbox_states[table] = select_all_state
                        st.session_state[f"table_checkbox_{table}"] = select_all_state
                
                # Check if all tables are currently selected
                all_tables_selected = all(
                    st.session_state.table_checkbox_states.get(t, False) 
                    for t in (st.session_state.table_options or [])
                ) if st.session_state.table_options else False
                
                st.checkbox(
                    "Select All Tables", 
                    value=all_tables_selected,
                    key="select_all_tables_widget",
                    on_change=toggle_file_select_all
                )
                
                selected_tables = []
                for t in st.session_state.table_options or []:
                    # Use callback to update state immediately
                    def make_table_callback(tbl):
                        def callback():
                            st.session_state.table_checkbox_states[tbl] = st.session_state[f"table_checkbox_{tbl}"]
                        return callback
                    
                    # Initialize widget key if not present
                    if f"table_checkbox_{t}" not in st.session_state:
                        st.session_state[f"table_checkbox_{t}"] = st.session_state.table_checkbox_states.get(t, False)
                    
                    checked = st.checkbox(
                        t, 
                        key=f"table_checkbox_{t}",
                        on_change=make_table_callback(t)
                    )
                    
                    if checked:
                        selected_tables.append(t)
                upload_enabled = bool(selected_tables)
                if st.button("🚀 Upload Dataset", type="primary", use_container_width=True, disabled=not upload_enabled, key="upload_db_btn"):
                    with st.spinner("Uploading selected tables from database..."):
                        try:
                            # Call backend upload with selected tables
                            result = api_client.upload_dataset(
                                file_path=st.session_state.db_temp_path,
                                filename=uploaded_file.name,
                                enable_profiling=True,
                                tables=selected_tables
                            )
                            dataset_name = result.get("dataset_name")
                            st.success(f"✅ Database with selected tables uploaded as **'{dataset_name}'**!")
                            st.session_state.uploaded_db_info = result
                            st.session_state.schema_extracted = False
                            # Clean up temp state
                            st.session_state.db_temp_path = None
                            st.session_state.table_selection = None
                            st.session_state.table_options = None
                            st.session_state.table_checkbox_states = None
                            st.session_state.table_checkbox_options_snapshot = None
                            st.rerun()
                        except Exception as e:
                            st.error(f"❌ Upload error: {str(e)}")

            elif action == "Run SQL query and save as CSV":
                st.markdown("#### 📝 Run SQL Query and Save as CSV")
                sql_query = st.text_area("Enter your SQL query to extract data as CSV:", key="sql_query_input")
                if st.button("Run Query and Save as CSV", key="run_sql_to_csv_btn") and sql_query.strip():
                    import requests
                    with st.spinner("Running query and saving result as CSV..."):
                        try:
                            api_url = api_client.base_url + "/upload/sql_query_to_csv_temp"
                            with open(st.session_state.db_temp_path, "rb") as dbfile:
                                files = {"file": (uploaded_file.name, dbfile, "application/octet-stream")}
                                data = {"sql_query": sql_query}
                                response = requests.post(api_url, files=files, data=data, timeout=120)
                            response.raise_for_status()
                            data = response.json()
                            if data.get("success"):
                                st.success(f"CSV file generated: `{data['csv_file']}` with {data['row_count']} rows.")
                            else:
                                st.error("Failed to generate CSV file.")
                        except Exception as e:
                            st.error(f"Error: {e}")
        else:
            # Non-DB files: show upload button as before
            if st.button("🚀 Upload Dataset", type="primary", use_container_width=True):
                with st.spinner("📤 Uploading and processing dataset..."):
                    try:
                        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(uploaded_file.name).suffix) as tmp:
                            tmp.write(uploaded_file.getbuffer())
                            tmp_path = tmp.name
                        result = api_client.upload_dataset(
                            file_path=tmp_path,
                            filename=uploaded_file.name,
                            enable_profiling=True
                        )
                        dataset_name = result.get("dataset_name")
                        st.success(f"✅ Dataset **'{dataset_name}'** uploaded successfully!")
                        st.session_state.uploaded_db_info = result
                        st.session_state.schema_extracted = False
                        st.rerun()
                    except TimeoutError:
                        st.error("❌ Upload timed out. The file may be too large or the server is busy.")
                    except ConnectionError as e:
                        st.error(f"❌ Connection error: {str(e)}")
                    except Exception as e:
                        st.error(f"❌ Upload error: {str(e)}")
                        with st.expander("🔍 Technical Details"):
                            import traceback
                            st.code(traceback.format_exc())


def _show_database_section(api_client: APIClient, upload_result: dict):
    """Display database information and schema extraction section"""
    filename = upload_result.get("filename", "")
    tables = upload_result.get("tables", [])
    table_count = upload_result.get("table_count", len(tables))
    row_count = upload_result.get("row_count", 0)
    
    # Display database info
    st.markdown(f"""
    <div class="success-box">
        <strong>✅ Database Loaded: {filename}</strong><br><br>
        <em>📊 Database Info:</em><br>
        • File: <strong>{filename}</strong><br>
        • Tables: <strong>{table_count}</strong> ({', '.join(tables[:5])}{('...' if len(tables) > 5 else '')})<br>
        • Rows (first table): <strong>{row_count:,}</strong>
    </div>
    """, unsafe_allow_html=True)
    
    # Only show extract schema for database files
    file_type = upload_result.get("file_type", "")
    # Show extract schema if file_type is sqlite_db or filename ends with .db/.sqlite/.sqlite3
    is_sqlite = file_type == "sqlite_db" or filename.lower().endswith(('.db', '.sqlite', '.sqlite3'))
    if is_sqlite:
        st.markdown("### 🔍 Database Schema Extraction")
        st.info("📋 Extract complete database schema including tables, columns, primary keys, and foreign key relationships.")
        col1, col2 = st.columns([1, 2])
        with col1:
            if st.button("📋 Extract Schema", type="primary", use_container_width=True, key="extract_schema_btn"):
                st.session_state.schema_extracted = True
                st.rerun()
        with col2:
            st.caption("⚡ This will analyze the database structure and save schema metadata for future use.")
        # Show schema extraction results if already extracted
        if st.session_state.schema_extracted:
            _extract_and_display_schema(api_client, filename)
    
    # Next steps info
    st.markdown("""
    <div class="info-box">
        <strong>👉 Next Steps:</strong><br>
        • Click <strong>📋 Extract Schema</strong> above to analyze database structure<br>
        • Go to <strong>🔗 Multi-Table DB</strong> page for advanced multi-table analysis<br>
        • Validate relational integrity and get AI recommendations
    </div>
    """, unsafe_allow_html=True)


def _extract_and_display_schema(api_client: APIClient, dataset_name: str):
    """Extract database schema and display results"""
    with st.spinner(f"🔍 Extracting schema from '{dataset_name}'..."):
        try:
            # Check if we have pre-extracted schema from database connection (Snowflake/Azure SQL/SQL Server)
            if st.session_state.get('db_schema_data') and st.session_state.get('db_extraction_result'):
                # Use pre-extracted schema from Test Connection, filtered for selected tables
                extraction_result = st.session_state.db_extraction_result
                selected_tables = extraction_result.get('tables', [])
                full_schema_data = st.session_state.db_schema_data
                
                # Filter schema for only the tables that were extracted
                tables_data = {
                    table: full_schema_data[table] 
                    for table in selected_tables 
                    if table in full_schema_data
                }
                
                # Calculate metadata
                total_columns = sum(len(table_info.get('columns', [])) for table_info in tables_data.values())
                total_fks = sum(len(table_info.get('foreign_keys', [])) for table_info in tables_data.values())
                total_rows = sum(table_info.get('row_count', 0) for table_info in tables_data.values())
                
                metadata = {
                    "total_tables": len(tables_data),
                    "total_columns": total_columns,
                    "total_foreign_keys": total_fks,
                    "total_rows": total_rows
                }
                
                # Calculate relationships
                relationships = {}
                for table_name, table_info in tables_data.items():
                    deps = []
                    for fk in table_info.get('foreign_keys', []):
                        ref_table = fk.get('references_table', '')
                        if ref_table and ref_table in tables_data:
                            deps.append(ref_table)
                    relationships[table_name] = list(set(deps))
                
                # Calculate topological order
                topological_order = []
                remaining = set(tables_data.keys())
                while remaining:
                    # Find tables with no dependencies or all dependencies satisfied
                    ready = [t for t in remaining if not relationships.get(t) or all(d in topological_order for d in relationships.get(t, []))]
                    if not ready:
                        # Circular dependency or unresolved - just add remaining in any order
                        ready = list(remaining)
                    topological_order.extend(ready)
                    remaining -= set(ready)
                
                schema = {
                    "metadata": metadata,
                    "tables": tables_data,
                    "relationships": relationships,
                    "topological_order": topological_order
                }
                
                success = True
                
            else:
                # Standard SQLite file upload - call schema extraction endpoint
                response = api_client.get(
                    "/relational/schema/extract",
                    params={"dataset_name": dataset_name}
                )
                
                success = response.get("success")
                if success:
                    schema = response.get("schema", {})
                    metadata = schema.get("metadata", {})
                    tables_data = schema.get("tables", {})
                    relationships = schema.get("relationships", {})
                    topological_order = schema.get("topological_order", [])
            
            # Display schema if extraction was successful
            if success:
                st.success("✅ Schema extracted successfully!")
                
                # Display schema summary
                st.markdown("### 📊 Schema Summary")
                
                col1, col2, col3, col4 = st.columns(4)
                
                with col1:
                    total_tables = metadata.get("total_tables", len(tables_data))
                    st.metric("📋 Tables", total_tables)
                
                with col2:
                    total_columns = metadata.get("total_columns", 0)
                    st.metric("📝 Columns", total_columns)
                
                with col3:
                    total_fks = metadata.get("total_foreign_keys", 0)
                    st.metric("🔗 Foreign Keys", total_fks)
                
                with col4:
                    total_rows = metadata.get("total_rows", 0)
                    st.metric("📊 Total Rows", f"{total_rows:,}")
                
                # Display table details
                st.markdown("### 📋 Tables Overview")
                
                for table_name, table_info in tables_data.items():
                    row_count = table_info.get('row_count', 0)
                    columns = table_info.get("columns", [])
                    pks = table_info.get("primary_keys", [])
                    fks = table_info.get("foreign_keys", [])
                    
                    with st.expander(f"📊 {table_name} ({row_count:,} rows, {len(columns)} columns)"):
                        col1, col2 = st.columns(2)
                        
                        with col1:
                            st.markdown("**Columns:**")
                            for col in columns:
                                is_pk = col.get("is_primary_key", col.get("pk", 0))
                                pk_marker = "🔑 " if is_pk else "   "
                                notnull = col.get("notnull", False)
                                null_marker = "" if notnull else " (nullable)"
                                col_name = col.get('name', '')
                                col_type = col.get('type', '')
                                st.text(f"{pk_marker}{col_name} ({col_type}){null_marker}")
                        
                        with col2:
                            st.markdown("**Primary Keys:**")
                            if pks:
                                for pk in pks:
                                    st.text(f"🔑 {pk}")
                            else:
                                st.text("⚠️ No primary keys defined")
                            
                            st.markdown("**Foreign Keys:**")
                            if fks:
                                for fk in fks:
                                    # Handle both Snowflake format (column, references_table, references_column)
                                    # and SQLite format (from_column, to_table, to_column)
                                    from_col = fk.get('column', fk.get('from_column', fk.get('from', '')))
                                    to_table = fk.get('references_table', fk.get('to_table', fk.get('table', '')))
                                    to_col = fk.get('references_column', fk.get('to_column', fk.get('to', '')))
                                    st.text(f"🔗 {from_col} → {to_table}.{to_col}")
                            else:
                                st.text("No foreign keys")
                            
                            # Display unique constraints for Snowflake/Azure SQL/SQL Server
                            unique_constraints = table_info.get('unique_constraints', [])
                            if unique_constraints:
                                st.markdown("**Unique Constraints:**")
                                for uc in unique_constraints:
                                    cols = uc.get('columns', [])
                                    if cols:
                                        st.text(f"🔒 {', '.join(cols)}")
                
                # Display table dependencies
                if relationships:
                    st.markdown("### 🔗 Table Dependencies")
                    has_dependencies = False
                    for table_name, deps in relationships.items():
                        if deps:
                            has_dependencies = True
                            deps_str = ', '.join(deps)
                            st.info(f"**{table_name}** depends on: {deps_str}")
                    
                    if not has_dependencies:
                        st.info("ℹ️ No dependencies found - all tables are independent")
                
                # Display recommended processing order
                if topological_order:
                    st.markdown("### 📊 Recommended Processing Order")
                    st.info(
                        f"Process tables in this order to respect dependencies:\n\n"
                        f"**{' → '.join(topological_order)}**"
                    )
                    st.caption("💡 This order ensures parent tables are processed before child tables.")
                
                # Save info - only show for SQLite file uploads (not database connections)
                if not st.session_state.get('db_schema_data'):
                    st.markdown("### 💾 Schema File Saved")
                    schema_file = response.get("schema_file", "N/A")
                    st.success(f"✅ Schema metadata saved to: `{schema_file}`")
                    st.caption("📌 This file will be automatically used for profiling, validation, and transformation operations.")
                else:
                    st.markdown("### 📊 Schema Source")
                    st.info(f"✅ Schema extracted from {st.session_state.get('db_connection_params', {}).get('db_type', 'database').upper()} during Test Connection")
                    st.caption("📌 This schema represents the structure from the source database (Snowflake/Azure SQL/SQL Server)")
                
                # Download option
                st.markdown("### 📥 Download Schema")
                import json
                schema_json = json.dumps(schema, indent=2)
                st.download_button(
                    label="💾 Download Schema JSON",
                    data=schema_json,
                    file_name=f"{Path(dataset_name).stem}_schema.json",
                    mime="application/json",
                    use_container_width=True
                )
            
            else:
                # Error case - only for SQLite file uploads
                if 'response' in locals():
                    error_msg = response.get('error', 'Unknown error')
                    st.error(f"❌ Schema extraction failed: {error_msg}")
                    st.info("💡 Try uploading the database file again or check if it's a valid SQLite database.")
                else:
                    st.error("❌ Schema extraction failed")
        
        except Exception as e:
            st.error(f"❌ Error extracting schema: {str(e)}")
            with st.expander("🔍 Technical Details"):
                import traceback
                st.code(traceback.format_exc())


def _display_extraction_result(api_client: APIClient, response: dict):
    """Display extraction result with schema extraction option"""
    st.success(f"✅ {response.get('message', 'Data extracted successfully!')}")
    
    # Display extraction details
    st.markdown("### 📊 Extraction Summary")
    
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("File Name", response.get("filename", "N/A"))
    with col2:
        st.metric("Total Rows", f"{response.get('row_count', 0):,}")
    with col3:
        st.metric("Tables", len(response.get("tables", [])))
    
    # Show file details
    st.info(f"""
    **File saved to:** `{response.get('filepath', 'N/A')}`
    
    **Extracted tables:** {', '.join(response.get('tables', []))}
    """)
    
    # Show Extract Schema button only for SQLite files
    if response.get("file_type") == "sqlite":
        st.markdown("---")
        st.markdown("### 🔍 Database Schema Extraction")
        st.info("📋 Extract complete database schema including tables, columns, primary keys, and foreign key relationships from the extracted file.")
        
        col1, col2 = st.columns([1, 2])
        with col1:
            if st.button("📋 Extract Schema", type="primary", use_container_width=True, key="extract_schema_db_btn"):
                st.session_state.db_schema_extracted = True
                st.rerun()
        with col2:
            st.caption("⚡ This will analyze the extracted database structure and save schema metadata.")
        
        # Show schema extraction results if already extracted
        if st.session_state.get('db_schema_extracted', False):
            dataset_name = response.get("filename", "")
            _extract_and_display_schema(api_client, dataset_name)
    
    # Next steps
    st.markdown("""
    <div class="info-box">
        <strong>👉 Next Steps:</strong><br>
        • The extracted file is now available in the uploads folder<br>
        • You can proceed to <strong>📊 Profile</strong> page for data profiling<br>
        • Or use the <strong>🤖 ADQA</strong> workflow for quality analysis and transformation
    </div>
    """, unsafe_allow_html=True)
    
    # Reset connection state
    st.markdown("---")
    if st.button("🔌 Connect to Another Database", use_container_width=True, key="connect_another_db"):
        st.session_state.db_connection_tested = False
        st.session_state.db_tables_list = []
        st.session_state.db_connection_params = {}
        st.session_state.db_extraction_result = None
        st.session_state.db_schema_extracted = False
        st.session_state.db_select_all_tables = False
        st.session_state.db_selected_tables = {}
        st.rerun()


def _render_database_connection_tab(api_client: APIClient):
    """Render the database connection tab for connecting to external databases"""
    st.markdown("### 🔌 Connect to External Database")
    
    st.info("""
    **Connect to an external database** and extract data to save as a file.
    The extracted file will be saved to the uploads folder and can be used with the standard profiling and ADQA workflow.
    """)
    
    # Initialize session state
    if 'db_connection_tested' not in st.session_state:
        st.session_state.db_connection_tested = False
    if 'db_tables_list' not in st.session_state:
        st.session_state.db_tables_list = []
    if 'db_connection_params' not in st.session_state:
        st.session_state.db_connection_params = {}
    if 'db_extraction_result' not in st.session_state:
        st.session_state.db_extraction_result = None
    if 'db_schema_extracted' not in st.session_state:
        st.session_state.db_schema_extracted = False
    if 'db_type' not in st.session_state:
        st.session_state.db_type = "SQLite"
    
    # Database type selector
    st.markdown("#### 🗄️ Select Database Type")
    db_type = st.selectbox(
        "Database Type",
        ["SQLite", "Azure SQL", # "PostgreSQL", 
         "Snowflake", "SQL Server"],
        key="db_type_selector",
        help="Choose the type of database you want to connect to"
    )
    
    st.session_state.db_type = db_type
    
    # Render appropriate connection form based on database type
    if db_type == "SQLite":
        _render_sqlite_connection_form(api_client)
    elif db_type == "Azure SQL":
        _render_azure_sql_connection_form(api_client)
    # elif db_type == "PostgreSQL":
    #     _render_placeholder_message("PostgreSQL")
    elif db_type == "Snowflake":
        _render_snowflake_connection_form(api_client)
    elif db_type == "SQL Server":
        _render_sql_server_connection_form(api_client)


def _render_sqlite_connection_form(api_client: APIClient):
    """Render SQLite connection form (original functionality)"""
    # Connection form
    with st.form("database_connection_form"):
        st.markdown("#### 📝 SQLite Database Connection Details")
        
        db_path = st.text_input(
            "Database File Path",
            placeholder="C:/data/mydb.db or D:/databases/sample.sqlite",
            help="Full path to the SQLite database file"
        )
        
        db_password = st.text_input(
            "Database Password (Optional)",
            type="password",
            help="Leave empty if database is not encrypted"
        )
        
        col1, col2 = st.columns(2)
        with col1:
            test_connection = st.form_submit_button(
                "🔍 Test Connection",
                use_container_width=True,
                type="primary"
            )
        with col2:
            if st.form_submit_button("🔄 Reset", use_container_width=True):
                st.session_state.db_connection_tested = False
                st.session_state.db_tables_list = []
                st.session_state.db_connection_params = {}
                st.session_state.db_extraction_result = None
                st.session_state.db_schema_extracted = False
                st.rerun()
    
    # Test connection
    if test_connection and db_path:
        with st.spinner("🔍 Testing database connection..."):
            try:
                response = api_client.post(
                    "/upload/test-connection",
                    json={
                        "db_type": "sqlite",
                        "db_path": db_path,
                        "db_password": db_password if db_password else None
                    }
                )
                
                if response.get("success"):
                    st.session_state.db_connection_tested = True
                    st.session_state.db_tables_list = response.get("tables", [])
                    st.session_state.db_connection_params = {
                        "db_type": "sqlite",
                        "db_path": db_path,
                        "db_password": db_password if db_password else None
                    }
                    st.success(f"✅ {response.get('message', 'Connection successful!')}")
                    st.rerun()
                else:
                    st.error(f"❌ Connection failed: {response.get('message', 'Unknown error')}")
                    if response.get("error_details"):
                        with st.expander("🔍 Error Details"):
                            st.code(response.get("error_details"))
            
            except Exception as e:
                st.error(f"❌ Connection error: {str(e)}")
                with st.expander("🔍 Technical Details"):
                    import traceback
                    st.code(traceback.format_exc())
    
    # Show extraction options if connection tested successfully
    if st.session_state.db_connection_tested and st.session_state.db_tables_list:
        _render_extraction_section(api_client)


def _render_azure_sql_connection_form(api_client: APIClient):
    """Render Azure SQL connection form"""
    with st.form("azure_sql_connection_form"):
        st.markdown("#### 📝 Azure SQL Database Connection Details")
        
        col1, col2 = st.columns(2)
        with col1:
            db_server = st.text_input(
                "DB Server",
                placeholder="myserver.database.windows.net",
                help="Azure SQL Server hostname"
            )
            db_name = st.text_input(
                "DB Name",
                placeholder="mydatabase",
                help="Database name"
            )
            db_schema = st.text_input(
                "DB Schema",
                placeholder="dbo",
                value="dbo",
                help="Database schema (default: dbo)"
            )
        
        with col2:
            db_driver = st.selectbox(
                "DB Driver",
                [
                    "ODBC Driver 17 for SQL Server",
                    "ODBC Driver 18 for SQL Server",
                    "SQL Server Native Client 11.0"
                ],
                help="ODBC driver for SQL Server"
            )
            db_username = st.text_input(
                "DB Username",
                placeholder="username",
                help="Database username"
            )
            db_password = st.text_input(
                "DB Password",
                type="password",
                help="Database password"
            )
        
        db_auth_mode = st.selectbox(
            "DB Auth Mode",
            ["SQL Authentication", "Azure Active Directory - Password", "Azure Active Directory - Integrated"],
            help="Authentication mode for Azure SQL"
        )
        
        col1, col2 = st.columns(2)
        with col1:
            test_connection = st.form_submit_button(
                "🔍 Test Connection",
                use_container_width=True,
                type="primary"
            )
        with col2:
            if st.form_submit_button("🔄 Reset", use_container_width=True):
                st.session_state.db_connection_tested = False
                st.session_state.db_tables_list = []
                st.session_state.db_connection_params = {}
                st.session_state.db_extraction_result = None
                st.session_state.db_schema_extracted = False
                st.rerun()
    
    # Test connection for Azure SQL
    if test_connection:
        if not all([db_server, db_name, db_username, db_password]):
            st.error("❌ Please fill in all required fields (Server, Database Name, Username, Password)")
        else:
            with st.spinner("� Testing Azure SQL connection..."):
                try:
                    response = api_client.post(
                        "/upload/test-connection",
                        json={
                            "db_type": "azure_sql",
                            "db_server": db_server,
                            "db_name": db_name,
                            "db_schema": db_schema,
                            "db_driver": db_driver,
                            "db_username": db_username,
                            "db_password": db_password,
                            "db_auth_mode": db_auth_mode
                        }
                    )
                    
                    if response.get("success"):
                        st.session_state.db_connection_tested = True
                        st.session_state.db_tables_list = response.get("tables", [])
                        st.session_state.db_connection_params = {
                            "db_type": "azure_sql",
                            "db_server": db_server,
                            "db_name": db_name,
                            "db_schema": db_schema,
                            "db_driver": db_driver,
                            "db_username": db_username,
                            "db_password": db_password,
                            "db_auth_mode": db_auth_mode
                        }
                        st.success(f"✅ {response.get('message', 'Connection successful!')}")
                        st.rerun()
                    else:
                        st.error(f"❌ Connection failed: {response.get('message', 'Unknown error')}")
                        if response.get("error_details"):
                            with st.expander("🔍 Error Details"):
                                st.code(response.get("error_details"))
                
                except Exception as e:
                    st.error(f"❌ Connection error: {str(e)}")
                    with st.expander("🔍 Technical Details"):
                        import traceback
                        st.code(traceback.format_exc())
    
    # Show schema information immediately after Test Connection (for Snowflake)
    if st.session_state.db_connection_tested and st.session_state.get('db_schema_data'):
        st.markdown("---")
        st.markdown("### 📊 Schema Information")
        st.success("✅ Schema metadata retrieved successfully!")
        
        schema_data = st.session_state.db_schema_data
        
        # Display schema summary
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("📋 Tables", len(schema_data))
        with col2:
            total_cols = sum(len(table.get('columns', [])) for table in schema_data.values())
            st.metric("📝 Columns", total_cols)
        with col3:
            total_pks = sum(len(table.get('primary_keys', [])) for table in schema_data.values())
            st.metric("🔑 Primary Keys", total_pks)
        with col4:
            total_fks = sum(len(table.get('foreign_keys', [])) for table in schema_data.values())
            st.metric("🔗 Foreign Keys", total_fks)
        
        # Display table details
        st.markdown("#### 📋 Tables Overview")
        for table_name, table_info in schema_data.items():
            row_count = table_info.get('row_count', 0)
            columns = table_info.get('columns', [])
            pks = table_info.get('primary_keys', [])
            fks = table_info.get('foreign_keys', [])
            unique_constraints = table_info.get('unique_constraints', [])
            
            with st.expander(f"📊 {table_name} ({row_count:,} rows, {len(columns)} columns)"):
                col1, col2 = st.columns(2)
                
                with col1:
                    st.markdown("**Columns:**")
                    for col in columns:
                        is_pk = col.get('is_primary_key', False)
                        pk_marker = "🔑 " if is_pk else "   "
                        nullable = col.get('nullable', True)
                        null_marker = " (nullable)" if nullable else ""
                        col_name = col.get('name', '')
                        col_type = col.get('type', '')
                        st.text(f"{pk_marker}{col_name} ({col_type}){null_marker}")
                
                with col2:
                    st.markdown("**Primary Keys:**")
                    if pks:
                        for pk in pks:
                            st.text(f"🔑 {pk}")
                    else:
                        st.text("⚠️ No primary keys defined")
                    
                    st.markdown("**Foreign Keys:**")
                    if fks:
                        for fk in fks:
                            col_name = fk.get('column', '')
                            ref_table = fk.get('references_table', '')
                            ref_col = fk.get('references_column', '')
                            st.text(f"🔗 {col_name} → {ref_table}.{ref_col}")
                    else:
                        st.text("No foreign keys")
                    
                    if unique_constraints:
                        st.markdown("**Unique Constraints:**")
                        for uc in unique_constraints:
                            cols = uc.get('columns', [])
                            st.text(f"🔒 {', '.join(cols)}")
    
    # Show extraction options if connection tested successfully
    if st.session_state.db_connection_tested and st.session_state.db_tables_list:
        _render_extraction_section(api_client)




def _render_snowflake_connection_form(api_client: APIClient):
    """Render Snowflake connection form"""
    with st.form("snowflake_connection_form"):
        st.markdown("#### ❄️ Snowflake Connection Details")
        
        col1, col2 = st.columns(2)
        with col1:
            snowflake_account = st.text_input(
                "Account Identifier *",
                placeholder="xy12345.us-east-1",
                help="Snowflake account identifier (e.g., xy12345.us-east-1)"
            )
            snowflake_user = st.text_input(
                "Username *",
                placeholder="your_username",
                help="Snowflake username"
            )
            snowflake_warehouse = st.text_input(
                "Warehouse *",
                placeholder="COMPUTE_WH",
                help="Snowflake warehouse name"
            )
            snowflake_database = st.text_input(
                "Database *",
                placeholder="MY_DATABASE",
                help="Snowflake database name"
            )
        
        with col2:
            snowflake_schema = st.text_input(
                "Schema",
                placeholder="PUBLIC",
                value="PUBLIC",
                help="Snowflake schema name (default: PUBLIC)"
            )
            snowflake_role = st.text_input(
                "Role (Optional)",
                placeholder="ACCOUNTADMIN",
                help="Snowflake role (optional)"
            )
            snowflake_authenticator = st.selectbox(
                "Authentication Type",
                ["snowflake", "externalbrowser"],
                help="Authentication method (snowflake=password, externalbrowser=SSO)"
            )
            snowflake_password = st.text_input(
                "Password *",
                type="password",
                help="Snowflake password"
            )
        
        col1, col2 = st.columns(2)
        with col1:
            test_connection = st.form_submit_button(
                "🔍 Test Connection",
                use_container_width=True,
                type="primary"
            )
        with col2:
            if st.form_submit_button("🔄 Reset", use_container_width=True):
                st.session_state.db_connection_tested = False
                st.session_state.db_tables_list = []
                st.session_state.db_connection_params = {}
                st.session_state.db_extraction_result = None
                st.session_state.db_schema_extracted = False
                st.rerun()
    
    # Test connection for Snowflake
    if test_connection:
        if not all([snowflake_account, snowflake_user, snowflake_password, snowflake_warehouse, snowflake_database]):
            st.error("❌ Please fill in all required fields (marked with *)")
        else:
            with st.spinner("🔍 Testing Snowflake connection..."):
                try:
                    response = api_client.post(
                        "/upload/test-connection",
                        json={
                            "db_type": "snowflake",
                            "snowflake_account": snowflake_account,
                            "snowflake_user": snowflake_user,
                            "snowflake_password": snowflake_password,
                            "snowflake_warehouse": snowflake_warehouse,
                            "snowflake_database": snowflake_database,
                            "snowflake_schema": snowflake_schema or "PUBLIC",
                            "snowflake_role": snowflake_role if snowflake_role else None,
                            "snowflake_authenticator": snowflake_authenticator
                        }
                    )
                    
                    if response.get("success"):
                        st.session_state.db_connection_tested = True
                        st.session_state.db_tables_list = response.get("tables", [])
                        # Store schema_data if available (Snowflake returns this)
                        if response.get("schema_data"):
                            st.session_state.db_schema_data = response.get("schema_data")
                        st.session_state.db_connection_params = {
                            "db_type": "snowflake",
                            "snowflake_account": snowflake_account,
                            "snowflake_user": snowflake_user,
                            "snowflake_password": snowflake_password,
                            "snowflake_warehouse": snowflake_warehouse,
                            "snowflake_database": snowflake_database,
                            "snowflake_schema": snowflake_schema or "PUBLIC",
                            "snowflake_role": snowflake_role if snowflake_role else None,
                            "snowflake_authenticator": snowflake_authenticator
                        }
                        st.success(f"✅ {response.get('message', 'Connection successful!')}")
                        st.rerun()
                    else:
                        st.error(f"❌ Connection failed: {response.get('message', 'Unknown error')}")
                        if response.get("error_details"):
                            with st.expander("🔍 Error Details"):
                                st.code(response.get("error_details"))
                
                except Exception as e:
                    st.error(f"❌ Connection error: {str(e)}")
                    with st.expander("🔍 Technical Details"):
                        import traceback
                        st.code(traceback.format_exc())
    
    # Show extraction options if connection tested successfully
    if st.session_state.db_connection_tested and st.session_state.db_tables_list:
        _render_extraction_section(api_client)


def _render_sql_server_connection_form(api_client: APIClient):
    """Render SQL Server connection form"""
    with st.form("sql_server_connection_form"):
        st.markdown("#### 🗄️ SQL Server Connection Details")
        
        col1, col2 = st.columns(2)
        with col1:
            sql_server_host = st.text_input(
                "Server Host/IP *",
                placeholder="172.16.10.30 or server.domain.com",
                help="SQL Server hostname or IP address"
            )
            sql_server_database = st.text_input(
                "Database Name *",
                placeholder="MT_Training",
                help="Database name"
            )
            sql_server_schema = st.text_input(
                "Schema",
                placeholder="dbo",
                value="dbo",
                help="Database schema (default: dbo)"
            )
            sql_server_username = st.text_input(
                "Username *",
                placeholder="bharathmo",
                help="SQL Server username"
            )
        
        with col2:
            sql_server_port = st.text_input(
                "Port",
                placeholder="1433",
                value="1433",
                help="SQL Server port (default: 1433)"
            )
            sql_server_password = st.text_input(
                "Password *",
                type="password",
                help="SQL Server password"
            )
            sql_server_driver = st.selectbox(
                "ODBC Driver",
                [
                    "ODBC Driver 18 for SQL Server",
                    "ODBC Driver 17 for SQL Server",
                    "SQL Server Native Client 11.0"
                ],
                help="ODBC driver for SQL Server"
            )
            sql_server_timeout = st.number_input(
                "Connection Timeout (seconds)",
                min_value=5,
                max_value=120,
                value=30,
                help="Connection timeout in seconds"
            )
        
        st.markdown("##### 🔐 Security Options")
        col3, col4 = st.columns(2)
        with col3:
            sql_server_encrypt = st.checkbox(
                "Use Encryption",
                value=True,
                help="Enable encrypted connection (recommended)"
            )
        with col4:
            sql_server_trust_cert = st.checkbox(
                "Trust Server Certificate",
                value=False,
                help="Trust server certificate without validation (use for self-signed certificates)"
            )
        
        col1, col2 = st.columns(2)
        with col1:
            test_connection = st.form_submit_button(
                "🔍 Test Connection",
                use_container_width=True,
                type="primary"
            )
        with col2:
            if st.form_submit_button("🔄 Reset", use_container_width=True):
                st.session_state.db_connection_tested = False
                st.session_state.db_tables_list = []
                st.session_state.db_connection_params = {}
                st.session_state.db_extraction_result = None
                st.session_state.db_schema_extracted = False
                st.rerun()
    
    # Test connection for SQL Server
    if test_connection:
        if not all([sql_server_host, sql_server_database, sql_server_username, sql_server_password]):
            st.error("❌ Please fill in all required fields (marked with *)")
        else:
            with st.spinner("🔍 Testing SQL Server connection..."):
                try:
                    response = api_client.post(
                        "/upload/test-connection",
                        json={
                            "db_type": "sql_server",
                            "sql_server_host": sql_server_host,
                            "sql_server_port": sql_server_port,
                            "sql_server_database": sql_server_database,
                            "sql_server_username": sql_server_username,
                            "sql_server_password": sql_server_password,
                            "sql_server_schema": sql_server_schema,
                            "sql_server_driver": sql_server_driver,
                            "sql_server_encrypt": sql_server_encrypt,
                            "sql_server_trust_cert": sql_server_trust_cert,
                            "sql_server_timeout": sql_server_timeout
                        }
                    )
                    
                    if response.get("success"):
                        st.session_state.db_connection_tested = True
                        st.session_state.db_tables_list = response.get("tables", [])
                        st.session_state.db_connection_params = {
                            "db_type": "sql_server",
                            "sql_server_host": sql_server_host,
                            "sql_server_port": sql_server_port,
                            "sql_server_database": sql_server_database,
                            "sql_server_username": sql_server_username,
                            "sql_server_password": sql_server_password,
                            "sql_server_schema": sql_server_schema,
                            "sql_server_driver": sql_server_driver,
                            "sql_server_encrypt": sql_server_encrypt,
                            "sql_server_trust_cert": sql_server_trust_cert,
                            "sql_server_timeout": sql_server_timeout
                        }
                        st.success(f"✅ {response.get('message', 'Connection successful!')}")
                        st.rerun()
                    else:
                        st.error(f"❌ Connection failed: {response.get('message', 'Unknown error')}")
                        if response.get("error_details"):
                            with st.expander("🔍 Error Details"):
                                st.code(response.get("error_details"))
                
                except Exception as e:
                    st.error(f"❌ Connection error: {str(e)}")
                    with st.expander("🔍 Technical Details"):
                        import traceback
                        st.code(traceback.format_exc())
    
    # Show extraction options if connection tested successfully
    if st.session_state.db_connection_tested and st.session_state.db_tables_list:
        _render_extraction_section(api_client)


def _render_placeholder_message(db_type: str):
    """Render placeholder message for databases not yet supported"""
    st.markdown(f"#### 🚧 Connect to {db_type}")
    
    st.info(f"""
    **{db_type} Connection - Coming Soon**
    
    {db_type} database connectivity is under development. This feature will allow you to:
    - Connect directly to {db_type} databases
    - Extract schemas and metadata
    - Run queries and export data
    - Perform data profiling and quality analysis
    
    Stay tuned for updates!
    """)
    
    st.warning(f"⚠️ For now, please export your {db_type} data to a file (CSV, Excel, or SQLite) and use the **File Upload** tab.")


def _render_extraction_section(api_client: APIClient):
    """Render the extraction section for connected databases"""
    # Check if we have a previous extraction result to display
    if st.session_state.get('db_extraction_result'):
        _display_extraction_result(api_client, st.session_state.db_extraction_result)
        return  # Don't show extraction form again
    
    st.markdown("---")
    st.markdown("### 📊 Data Extraction")
    
    tables = st.session_state.db_tables_list
    db_params = st.session_state.db_connection_params
    
    st.success(f"✅ Connected to database with {len(tables)} tables")
    
    # Extraction method selection
    extraction_method = st.radio(
        "Choose extraction method:",
        ["Select Tables", "Custom SQL Query"],
        help="Select specific tables or write a custom query"
    )
    
    selected_tables = []
    sql_query = None
    
    if extraction_method == "Select Tables":
        st.markdown("#### ✅ Select Tables to Extract")
        
        # Initialize session state for table checkboxes
        if 'db_select_all_tables' not in st.session_state:
            st.session_state.db_select_all_tables = False
        if 'db_selected_tables' not in st.session_state:
            st.session_state.db_selected_tables = {}
        
        # Initialize all table states if not present
        for table in tables:
            if table not in st.session_state.db_selected_tables:
                st.session_state.db_selected_tables[table] = False
        
        # Select all checkbox with on_change callback
        def toggle_select_all():
            """Callback to update all table selections"""
            select_all_state = st.session_state.select_all_db_tables_widget
            # Get tables from session state to avoid scope issues
            current_tables = st.session_state.get('db_tables_list', [])
            for table in current_tables:
                # Update both the state dict AND the widget keys
                st.session_state.db_selected_tables[table] = select_all_state
                st.session_state[f"db_table_checkbox_{table}"] = select_all_state
            st.session_state.db_select_all_tables = select_all_state
        
        # Check if all tables are currently selected (for checkbox state)
        all_selected = all(st.session_state.db_selected_tables.get(t, False) for t in tables) if tables else False
        
        st.checkbox(
            "Select All Tables", 
            value=all_selected,
            key="select_all_db_tables_widget",
            on_change=toggle_select_all
        )
        
        # Table selection with preview
        selected_tables = []
        for table in tables:
            col1, col2 = st.columns([3, 1])
            with col1:
                # Use a callback to update state immediately
                def make_callback(tbl):
                    def callback():
                        st.session_state.db_selected_tables[tbl] = st.session_state[f"db_table_checkbox_{tbl}"]
                    return callback
                
                # Initialize widget key if not present
                if f"db_table_checkbox_{table}" not in st.session_state:
                    st.session_state[f"db_table_checkbox_{table}"] = st.session_state.db_selected_tables.get(table, False)
                
                is_checked = st.checkbox(
                    f"📋 {table}", 
                    key=f"db_table_checkbox_{table}",
                    on_change=make_callback(table)
                )
                
                if is_checked:
                    selected_tables.append(table)
            with col2:
                if st.button("👁️ Preview", key=f"preview_{table}"):
                    _preview_table(api_client, db_params, table)
    
    else:  # Custom SQL Query
        st.markdown("#### 📝 Custom SQL Query")
        sql_query = st.text_area(
            "Enter SQL query:",
            placeholder="SELECT * FROM customers WHERE status = 'active'",
            height=150,
            help="Write a custom SQL query to extract specific data"
        )
        
        if sql_query:
            st.info("💡 Query result will be saved as a single table named 'query_result'")
    
    # Output options
    st.markdown("#### 💾 Output File")
    
    output_name = st.text_input(
        "Output Name (Optional)",
        placeholder="my_extracted_data",
        help="Custom name for the output file (timestamp will be added)"
    )
    
    # Extract and save button
    can_extract = (extraction_method == "Select Tables" and selected_tables) or \
                  (extraction_method == "Custom SQL Query" and sql_query)
    
    if st.button(
        "📥 Extract & Save Data",
        type="primary",
        use_container_width=True,
        disabled=not can_extract
    ):
        with st.spinner("📥 Extracting data and saving file..."):
            try:
                # Build request based on database type
                request_data = {
                    "db_type": db_params.get("db_type", "sqlite"),
                    "tables": selected_tables if extraction_method == "Select Tables" else None,
                    "sql_query": sql_query if extraction_method == "Custom SQL Query" else None,
                    "output_format": "sqlite",
                    "output_name": output_name if output_name else None
                }
                
                # Add database-specific parameters
                if db_params.get("db_type") == "azure_sql":
                    request_data.update({
                        "db_server": db_params.get("db_server"),
                        "db_name": db_params.get("db_name"),
                        "db_schema": db_params.get("db_schema"),
                        "db_driver": db_params.get("db_driver"),
                        "db_username": db_params.get("db_username"),
                        "db_password": db_params.get("db_password"),
                        "db_auth_mode": db_params.get("db_auth_mode")
                    })
                elif db_params.get("db_type") == "sql_server":
                    request_data.update({
                        "sql_server_host": db_params.get("sql_server_host"),
                        "sql_server_port": db_params.get("sql_server_port"),
                        "sql_server_database": db_params.get("sql_server_database"),
                        "sql_server_username": db_params.get("sql_server_username"),
                        "sql_server_password": db_params.get("sql_server_password"),
                        "sql_server_schema": db_params.get("sql_server_schema"),
                        "sql_server_driver": db_params.get("sql_server_driver"),
                        "sql_server_encrypt": db_params.get("sql_server_encrypt"),
                        "sql_server_trust_cert": db_params.get("sql_server_trust_cert"),
                        "sql_server_timeout": db_params.get("sql_server_timeout")
                    })
                elif db_params.get("db_type") == "snowflake":
                    request_data.update({
                        "snowflake_account": db_params.get("snowflake_account"),
                        "snowflake_user": db_params.get("snowflake_user"),
                        "snowflake_password": db_params.get("snowflake_password"),
                        "snowflake_warehouse": db_params.get("snowflake_warehouse"),
                        "snowflake_database": db_params.get("snowflake_database"),
                        "snowflake_schema": db_params.get("snowflake_schema"),
                        "snowflake_role": db_params.get("snowflake_role"),
                        "snowflake_authenticator": db_params.get("snowflake_authenticator"),
                        "snowflake_schema_data": st.session_state.get('db_schema_data', {})
                    })
                else:
                    # SQLite parameters
                    request_data.update({
                        "db_path": db_params["db_path"],
                        "db_password": db_params.get("db_password")
                    })
                
                response = api_client.post(
                    "/upload/connect-and-extract",
                    json=request_data
                )
                
                if response.get("success"):
                    # Store extraction info in session state for schema extraction
                    st.session_state.db_extraction_result = response
                    st.session_state.db_schema_extracted = False
                    st.rerun()  # Reload to show extraction result
                
                else:
                    st.error(f"❌ Extraction failed: {response.get('message', 'Unknown error')}")
                    if response.get("error_details"):
                        with st.expander("🔍 Error Details"):
                            st.code(response.get("error_details"))
            
            except Exception as e:
                st.error(f"❌ Extraction error: {str(e)}")
                with st.expander("🔍 Technical Details"):
                    import traceback
                    st.code(traceback.format_exc())


def _preview_table(api_client: APIClient, db_params: dict, table_name: str):
    """Preview table data in an expander"""
    with st.expander(f"👁️ Preview: {table_name}", expanded=True):
        with st.spinner(f"Loading preview for {table_name}..."):
            try:
                # Build request based on database type
                request_data = {
                    "db_type": db_params.get("db_type", "sqlite"),
                    "table_name": table_name,
                    "limit": 100
                }
                
                # Add database-specific parameters
                if db_params.get("db_type") == "azure_sql":
                    request_data.update({
                        "db_server": db_params.get("db_server"),
                        "db_name": db_params.get("db_name"),
                        "db_schema": db_params.get("db_schema"),
                        "db_driver": db_params.get("db_driver"),
                        "db_username": db_params.get("db_username"),
                        "db_password": db_params.get("db_password"),
                        "db_auth_mode": db_params.get("db_auth_mode")
                    })
                elif db_params.get("db_type") == "sql_server":
                    request_data.update({
                        "sql_server_host": db_params.get("sql_server_host"),
                        "sql_server_port": db_params.get("sql_server_port"),
                        "sql_server_database": db_params.get("sql_server_database"),
                        "sql_server_username": db_params.get("sql_server_username"),
                        "sql_server_password": db_params.get("sql_server_password"),
                        "sql_server_schema": db_params.get("sql_server_schema"),
                        "sql_server_driver": db_params.get("sql_server_driver"),
                        "sql_server_encrypt": db_params.get("sql_server_encrypt"),
                        "sql_server_trust_cert": db_params.get("sql_server_trust_cert"),
                        "sql_server_timeout": db_params.get("sql_server_timeout")
                    })
                elif db_params.get("db_type") == "snowflake":
                    request_data.update({
                        "snowflake_account": db_params.get("snowflake_account"),
                        "snowflake_user": db_params.get("snowflake_user"),
                        "snowflake_password": db_params.get("snowflake_password"),
                        "snowflake_warehouse": db_params.get("snowflake_warehouse"),
                        "snowflake_database": db_params.get("snowflake_database"),
                        "snowflake_schema": db_params.get("snowflake_schema"),
                        "snowflake_role": db_params.get("snowflake_role"),
                        "snowflake_authenticator": db_params.get("snowflake_authenticator")
                    })
                else:
                    # SQLite parameters
                    request_data.update({
                        "db_path": db_params["db_path"],
                        "db_password": db_params.get("db_password")
                    })
                
                response = api_client.post(
                    "/upload/preview-table",
                    json=request_data
                )
                
                if response.get("success"):
                    import pandas as pd
                    preview_data = response.get("preview_data", [])
                    
                    if preview_data:
                        df = pd.DataFrame(preview_data)
                        st.dataframe(df, use_container_width=True)
                        st.caption(f"Showing {len(df)} rows • {response.get('column_count', 0)} columns")
                    else:
                        st.info("No data to preview")
                else:
                    st.error(f"Failed to load preview: {response.get('message', 'Unknown error')}")
            
            except Exception as e:
                st.error(f"Preview error: {str(e)}")
