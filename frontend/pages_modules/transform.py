"""
Transform Data Page - Apply Recommendations
Full-featured transformation interface with session state, progress tracking, and individual/batch processing
"""
import streamlit as st
import glob
import json
import requests
from pathlib import Path
from services import APIClient
from utils.file_helpers import format_file_list, extract_filename_from_option

# Get API URL from config or use default
BACKEND_URL = "http://localhost:8000"


def render_transform_page(api_client: APIClient):
    """Render the comprehensive data transformation page"""
    
    # ============== INITIALIZATION ==============
    # Initialize session state
    if 'transformation_state' not in st.session_state:
        st.session_state.transformation_state = {
            'json_loaded': False,
            'transformations': [],
            'current_index': 0,
            'applied_transformations': [],
            'table_name': None,
            'json_path': None,
            'transformation_status': {},  # {id: 'pending'|'applied'|'failed'|'skipped'}
            'dataset_name': None,
            'metadata_summary': {}
        }
    
    # ============== PAGE HEADER ==============
    st.markdown("## 🔧 Data Transformation - Apply Recommendations")
    st.markdown("""
    <div class="info-box">
        📘 Apply transformations from your recommendations JSON file step by step.
        Preview each change before applying to the full dataset.
    </div>
    """, unsafe_allow_html=True)
    
    # ============== STEP 1: SELECT JSON AND DATASET ==============
    st.markdown("### 📋 Step 1: Select Recommendation File and Dataset")
    
    col1, col2 = st.columns(2)
    
    with col1:
        # Get available JSON files from final_recommendations
        project_root = Path(__file__).resolve().parent.parent.parent
        json_dir = project_root / "final_recommendations"
        all_json_files = list(json_dir.glob("*.json")) if json_dir.exists() else []
        
        if all_json_files:
            # Format and sort JSON files
            json_display_options, json_original_filenames = format_file_list(all_json_files, auto_detect_type=True)
            
            selected_json_display = st.selectbox(
                "Choose recommendation JSON file",
                options=json_display_options,
                help="Select a JSON file from final_recommendations folder"
            )
            
            selected_json = extract_filename_from_option(selected_json_display)
            json_full_path = str(json_dir / selected_json)
        else:
            st.warning("⚠️ No JSON files found in final_recommendations folder")
            st.info("💡 Generate recommendations first from the 'ADQA Analysis' page")
            st.stop()
    
    with col2:
        # Get available datasets from file storage (ONLY from uploads folder)
        try:
            resp = requests.get(f"{BACKEND_URL}/datasets", timeout=5)
            if resp.status_code == 200:
                datasets = resp.json().get('datasets', [])
                
                # Filter to show ONLY datasets from uploads folder (original files)
                upload_datasets = [
                    d for d in datasets 
                    if d.get('source') == 'uploads' and 'transform' not in d.get('name', '').lower()
                ]
                
                if upload_datasets:
                    st.info(f"📦 Found {len(upload_datasets)} original dataset(s) in uploads")
                    
                    # Sort by upload date (newest first) and format display
                    upload_datasets_sorted = sorted(
                        upload_datasets,
                        key=lambda x: x.get('upload_date', ''),
                        reverse=True
                    )
                    
                    dataset_options = []
                    for idx, ds in enumerate(upload_datasets_sorted):
                        name = ds['name']
                        file_type = ds.get('type', 'unknown')
                        
                        # Determine file type icon based on type field
                        if file_type == 'sqlite_db':
                            type_icon = "🗄️ Database"
                        elif file_type in ['csv', 'text/csv']:
                            type_icon = "📊 CSV"
                        elif file_type in ['xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet']:
                            type_icon = "📗 Excel"
                        else:
                            type_icon = "📄 File"
                        
                        # Add NEW badge ONLY for the first file (newest)
                        if idx == 0 and len(upload_datasets_sorted) > 1:
                            label = f"{type_icon} | 🆕 NEW | {name}"
                        else:
                            label = f"{type_icon} | {name}"
                        dataset_options.append((label, name))
                    
                    selected_display = st.selectbox(
                        "Choose dataset to transform",
                        options=[opt[0] for opt in dataset_options],
                        help="Select the dataset you want to apply transformations to (🆕 NEW = most recent)"
                    )
                    # Extract original filename
                    selected_table = next(opt[1] for opt in dataset_options if opt[0] == selected_display)
                else:
                    st.warning("⚠️ No datasets found. Upload a dataset first!")
                    st.stop()
            else:
                st.error("❌ Failed to fetch datasets")
                st.stop()
        except Exception as e:
            st.error(f"❌ Error fetching datasets: {str(e)}")
            st.stop()
    
    # Load JSON button
    if st.button("🔄 Load Transformations", use_container_width=True, type="primary"):
        with st.spinner("Loading transformations from JSON..."):
            try:
                # Convert to absolute path
                backend_dir = Path(__file__).resolve().parent.parent.parent
                abs_json_path = str(backend_dir / "final_recommendations" / selected_json)
                
                response = requests.post(
                    f"{BACKEND_URL}/parse-transformation-json",
                    params={"json_path": abs_json_path},
                    timeout=30
                )
                
                if response.status_code == 200:
                    result = response.json()
                    # Initialize all transformation statuses to 'pending' on load
                    transformation_status = {t['id']: 'pending' for t in result['transformations']}
                    st.session_state.transformation_state = {
                        'json_loaded': True,
                        'transformations': result['transformations'],
                        'current_index': 0,
                        'applied_transformations': [],
                        'table_name': selected_table,
                        'json_path': abs_json_path,
                        'dataset_name': result.get('dataset_name', 'Unknown'),
                        'metadata_summary': result.get('metadata_summary', {}),
                        'transformation_status': transformation_status
                    }
                    st.success(f"✅ Loaded {result['total_transformations']} transformations!")
                    st.rerun()
                else:
                    st.error(f"❌ Error loading JSON: {response.json().get('detail', 'Unknown error')}")
            
            except Exception as e:
                st.error(f"❌ Error: {str(e)}")
    
    # ============== TRANSFORMATIONS DISPLAY ==============
    if st.session_state.transformation_state['json_loaded']:
        st.divider()

        transformations = st.session_state.transformation_state['transformations']
        status_dict = st.session_state.transformation_state.get('transformation_status', {})

        # Count statuses
        status_counts = {
            'applied': sum(1 for s in status_dict.values() if s == 'applied'),
            'failed': sum(1 for s in status_dict.values() if s == 'failed'),
            'skipped': sum(1 for s in status_dict.values() if s == 'skipped'),
            'pending': len(transformations) - len(status_dict)
        }

        # (Removed separate pending transformations section. Pending count is shown in the progress metrics below.)

        # ============== PROGRESS OVERVIEW ==============
        # HIDDEN: Progress Overview section commented out per user request
        # st.markdown("### 📊 Progress Overview")
        # st.progress((status_counts['applied'] + status_counts['skipped']) / len(transformations) if transformations else 0)

        # # Detailed status breakdown
        # status_cols = st.columns(4)
        # with status_cols[0]:
        #     st.metric("✅ Applied", status_counts['applied'])
        # with status_cols[1]:
        #     st.metric("❌ Failed", status_counts['failed'])
        # with status_cols[2]:
        #     st.metric("⏭️ Skipped", status_counts['skipped'])
        # with status_cols[3]:
        #     st.metric("🟡 Pending", status_counts['pending'])

        # ============== QUICK ACTIONS ==============
        action_cols = st.columns([2, 1, 1, 1])
        with action_cols[0]:
            st.markdown("### 📋 All Transformations")
        with action_cols[1]:
            if st.button("🔄 Refresh View", use_container_width=True):
                st.rerun()
        with action_cols[2]:
            # Apply All button
            if st.button("🚀 Apply All", use_container_width=True, type="primary"):
                with st.spinner("Applying all transformations..."):
                    try:
                        response = requests.post(
                            f"{BACKEND_URL}/apply-all-transformations",
                            params={
                                "table_name": st.session_state.transformation_state['table_name'],
                                "json_path": st.session_state.transformation_state['json_path']
                            },
                            timeout=300  # 5 minutes for all transformations
                        )
                        if response.status_code == 200:
                            result = response.json()
                            summary = result['summary']
                            st.success(f"✅ {result['message']}")
                            # Show summary metrics
                            sum_cols = st.columns(4)
                            with sum_cols[0]:
                                st.metric("Total", summary['total'])
                            with sum_cols[1]:
                                st.metric("✅ Successful", summary['successful'])
                            with sum_cols[2]:
                                st.metric("❌ Failed", summary['failed'])
                            with sum_cols[3]:
                                st.metric("⏭️ Skipped", summary['skipped'])

                            # === NEW: Load backend status JSON and update UI ===
                            import os
                            import json as pyjson
                            # Get db_name from result or from status file path
                            status_file = None
                            if 'dataset_info' in result and 'status_file' in result['dataset_info']:
                                status_file = result['dataset_info']['status_file']
                            if status_file:
                                # status_file is relative to project root
                                project_root = Path(__file__).resolve().parent.parent.parent
                                status_path = project_root / status_file
                                if status_path.exists():
                                    with open(status_path, 'r') as sf:
                                        backend_status = pyjson.load(sf)
                                    # Map backend status to transformation_status dict
                                    # Structure: backend_status['tables'][table][column] = status
                                    transformation_status = {}
                                    for t in st.session_state.transformation_state['transformations']:
                                        # Use session state's table_name for single-table (CSV) transformations
                                        table = t.get('table') or st.session_state.transformation_state.get('table_name')
                                        column = t.get('column')
                                        tid = t['id']
                                        # If backend_status['tables'] has only one table, use that key for mapping
                                        backend_tables = backend_status.get('tables', {})
                                        if table not in backend_tables and len(backend_tables) == 1:
                                            table = list(backend_tables.keys())[0]
                                        status = backend_tables.get(table, {}).get(column, None)
                                        if status == 'success':
                                            transformation_status[tid] = 'applied'
                                        elif status == 'failed':
                                            transformation_status[tid] = 'failed'
                                        elif status == 'skipped':
                                            transformation_status[tid] = 'skipped'
                                        else:
                                            transformation_status[tid] = 'pending'
                                    st.session_state.transformation_state['transformation_status'] = transformation_status
                                else:
                                    st.warning(f"Status file not found: {status_path}")
                            else:
                                st.warning("No status file info returned from backend.")

                            # Show detailed results
                            with st.expander("📊 Detailed Results"):
                                for trans in result['transformations']:
                                    status_icon = {'success': '✅', 'failed': '❌', 'skipped': '⏭️'}.get(trans['status'], '❓')
                                    st.write(f"{status_icon} **{trans['column']}**: {trans['message']}")
                                    if trans.get('changes'):
                                        st.caption(f"   Changes: {trans['changes']}")
                            # Show dataset info
                            if 'dataset_info' in result:
                                info = result['dataset_info']
                                st.info(f"📊 Dataset: {info['original_shape']} → {info['final_shape']}")
                                st.caption(f"💾 Saved to: {info['working_file']}")
                            st.rerun()
                        else:
                            error_detail = response.json().get('detail', 'Unknown error')
                            st.error(f"❌ Apply All failed: {error_detail}")
                    except requests.exceptions.Timeout:
                        st.error("❌ Request timed out. Try applying transformations individually.")
                    except Exception as e:
                        st.error(f"❌ Error: {str(e)}")
                        with st.expander("🔍 Technical Details"):
                            import traceback
                            st.code(traceback.format_exc())
        with action_cols[3]:
            if st.button("Clear Selection", use_container_width=True):
                st.session_state.transformation_state = {
                    'json_loaded': False,
                    'transformations': [],
                    'current_index': 0,
                    'applied_transformations': [],
                    'table_name': None,
                    'json_path': None
                }
                st.rerun()

        st.divider()

        # ============== GROUP TRANSFORMATIONS BY TABLE ==============
        from collections import defaultdict
        table_groups = defaultdict(list)
        # Use session state's table_name for single-table (CSV) transformations
        csv_table_name = st.session_state.transformation_state.get('table_name', None)
        for t in transformations:
            # If table is missing or None, use csv_table_name
            table = t.get('table') or csv_table_name or 'Unknown Table'
            table_groups[table].append(t)

        # Use the table name from session state if available, otherwise fallback to the group key
        for table_name, table_transforms in table_groups.items():
            shown_name = table_name
            with st.expander(f"🗄️ Table: {shown_name}", expanded=False):
                for idx, current_transform in enumerate(table_transforms, 1):
                    transform_id = current_transform['id']
                    current_status = status_dict.get(transform_id, 'pending')
                    # Status badge
                    status_emojis = {
                        'pending': '🟡',
                        'applied': '✅',
                        'failed': '❌',
                        'skipped': '⏭️'
                    }
                    status_emoji = status_emojis.get(current_status, '⚪')
                    # Color coding for status
                    status_colors_bg = {
                        'pending': '#FFF3CD',  # Yellow
                        'applied': '#D1E7DD',  # Green
                        'failed': '#F8D7DA',   # Red
                        'skipped': '#E2E3E5'   # Gray
                    }
                    border_color = status_colors_bg.get(current_status, '#FFFFFF')
                    # Column expander
                    with st.expander(f"{status_emoji} Column: {current_transform['column']} - {current_status.upper()}", expanded=False):
                        detail_cols = st.columns([2, 1])
                        with detail_cols[0]:
                            st.markdown("**📝 Description:**")
                            st.info(current_transform['description'])
                            if current_transform.get('reason'):
                                st.markdown("**💡 Reason:**")
                                st.write(current_transform['reason'])
                            if current_transform.get('expected_outcome'):
                                st.markdown("**🎯 Expected Outcome:**")
                                st.write(current_transform['expected_outcome'])
                        with detail_cols[1]:
                            st.markdown("**📊 Details:**")
                            st.write(f"**Column:** `{current_transform['column']}`")
                            if 'dtype' in current_transform:
                                st.write(f"**Data Type:** `{current_transform['dtype']}`")
                            st.write(f"**Status:** {status_emoji} **{current_status.upper()}**")
                            if current_transform.get('quality_impact'):
                                st.write(f"**Quality Impact:** {current_transform['quality_impact']}")
                        # Code example
                        if current_transform.get('code_example'):
                            with st.expander("💻 View Transformation Code"):
                                st.code(current_transform['code_example'], language='python')
                        st.divider()
                        # Action buttons
                        btn_cols = st.columns([1, 1, 2])
                        with btn_cols[0]:
                            apply_disabled = (current_status == 'applied')
                            if st.button(f"✅ Apply", key=f"apply_{transform_id}", use_container_width=True, type="primary", disabled=apply_disabled):
                                try:
                                    st.info("🔄 Executing transformation...")
                                    response = requests.post(
                                        f"{BACKEND_URL}/apply-transformation",
                                        params={
                                            "table_name": st.session_state.transformation_state['table_name'],
                                            "transformation_id": transform_id,
                                            "json_path": st.session_state.transformation_state['json_path']
                                        },
                                        timeout=120
                                    )
                                    if response.status_code == 200:
                                        result = response.json()
                                        is_successful = result.get('success', False)
                                        if is_successful:
                                            # Update session state BEFORE showing message
                                            if 'transformation_status' not in st.session_state.transformation_state:
                                                st.session_state.transformation_state['transformation_status'] = {}
                                            st.session_state.transformation_state['transformation_status'][transform_id] = 'applied'
                                            st.session_state.transformation_state['applied_transformations'].append({
                                                'id': transform_id,
                                                'column': current_transform['column'],
                                                'description': current_transform['description'],
                                                'code': result.get('fixed_code') if result.get('llm_auto_fixed') else result.get('code_executed', ''),
                                                'rows_affected': result['rows_affected'],
                                                'llm_auto_fixed': result.get('llm_auto_fixed', False)
                                            })
                                            
                                            # NOW show the success message
                                            if result.get('llm_auto_fixed', False):
                                                st.success(f"✨ Applied successfully! Code was auto-fixed by LLM. Rows affected: {result['rows_affected']}")
                                                st.info(f"📊 Missing values: {result.get('missing_before', 0)} → {result.get('missing_after', 0)}")
                                                with st.expander("🤖 LLM Auto-Fix Details"):
                                                    st.write("**Original Error:**")
                                                    st.code(result.get('original_error', 'N/A'))
                                                    st.write("**Fixed Code:**")
                                                    st.code(result.get('fixed_code', 'N/A'), language='python')
                                            else:
                                                st.success(f"✅ Applied successfully! Rows affected: {result['rows_affected']}")
                                                if not result.get('changes_detected', True):
                                                    st.info("ℹ️ No changes detected - column is already in the correct format. This is normal!")
                                                else:
                                                    st.info(f"📊 Missing values: {result.get('missing_before', 0)} → {result.get('missing_after', 0)}")
                                            
                                            st.rerun()
                                        else:
                                            st.warning("⚠️ No changes detected. Please check the transformation code.")
                                            if 'transformation_status' not in st.session_state.transformation_state:
                                                st.session_state.transformation_state['transformation_status'] = {}
                                            st.session_state.transformation_state['transformation_status'][transform_id] = 'failed'
                                            st.rerun()
                                    else:
                                        if 'transformation_status' not in st.session_state.transformation_state:
                                            st.session_state.transformation_state['transformation_status'] = {}
                                        st.session_state.transformation_state['transformation_status'][transform_id] = 'failed'
                                        error_detail = response.json()
                                        error_msg = error_detail.get('detail', 'Unknown error')
                                        st.error(f"❌ Transformation failed: {error_msg}")
                                        if isinstance(error_detail.get('detail'), dict):
                                            if 'error' in error_detail['detail']:
                                                st.error(f"**Error:** {error_detail['detail']['error']}")
                                            if 'llm_fix_attempted' in error_detail['detail']:
                                                if error_detail['detail'].get('llm_fix_attempted'):
                                                    st.warning("🤖 **LLM Auto-Fix:** Attempted but unsuccessful")
                                                else:
                                                    st.info("💡 LLM auto-fix was not attempted for this error")
                                            if 'traceback' in error_detail['detail']:
                                                with st.expander("🐛 View Error Traceback"):
                                                    st.code(error_detail['detail']['traceback'])
                                            if 'original_code' in error_detail['detail'] and 'fixed_code' in error_detail['detail']:
                                                with st.expander("🔍 Code Comparison"):
                                                    col1, col2 = st.columns(2)
                                                    with col1:
                                                        st.write("**Original Code:**")
                                                        st.code(error_detail['detail']['original_code'], language='python')
                                                    with col2:
                                                        st.write("**LLM Fixed Code:**")
                                                        st.code(error_detail['detail']['fixed_code'], language='python')
                                        st.info("💡 **Tip:** Fix the error in the JSON file, reload transformations, or skip this one.")
                                        st.rerun()
                                except requests.exceptions.Timeout:
                                    st.error("❌ Request timeout. The transformation is taking too long.")
                                    if 'transformation_status' not in st.session_state.transformation_state:
                                        st.session_state.transformation_state['transformation_status'] = {}
                                    st.session_state.transformation_state['transformation_status'][transform_id] = 'failed'
                                    st.rerun()
                                except Exception as e:
                                    if 'transformation_status' not in st.session_state.transformation_state:
                                        st.session_state.transformation_state['transformation_status'] = {}
                                    st.session_state.transformation_state['transformation_status'][transform_id] = 'failed'
                                    st.error(f"❌ Error: {str(e)}")
                                    st.rerun()
                        with btn_cols[1]:
                            skip_disabled = (current_status in ['applied', 'skipped'])
                            if st.button(f"⏭️ Skip", key=f"skip_{transform_id}", use_container_width=True, disabled=skip_disabled):
                                if 'transformation_status' not in st.session_state.transformation_state:
                                    st.session_state.transformation_state['transformation_status'] = {}
                                st.session_state.transformation_state['transformation_status'][transform_id] = 'skipped'
                                st.success(f"⏭️ Skipped transformation #{idx}")
                                st.rerun()
                        with btn_cols[2]:
                            reset_disabled = (current_status == 'pending')
                            if st.button(f"🔄 Reset Status", key=f"reset_{transform_id}", use_container_width=True, disabled=reset_disabled):
                                if transform_id in st.session_state.transformation_state.get('transformation_status', {}):
                                    del st.session_state.transformation_state['transformation_status'][transform_id]
                                st.session_state.transformation_state['applied_transformations'] = [
                                    t for t in st.session_state.transformation_state['applied_transformations']
                                    if t['id'] != transform_id
                                ]
                                st.success(f"🔄 Reset transformation #{idx} to pending")
                                st.rerun()
                    st.markdown("<br>", unsafe_allow_html=True)

        # ============== FINAL SUMMARY ==============
        st.divider()
        st.markdown("### 📈 Final Summary")
        summary_cols = st.columns(4)
        with summary_cols[0]:
            st.success(f"### ✅ {status_counts['applied']}\n**Successfully Applied**")
        with summary_cols[1]:
            st.error(f"### ❌ {status_counts['failed']}\n**Failed**")
        with summary_cols[2]:
            st.info(f"### ⏭️ {status_counts['skipped']}\n**Skipped**")
        with summary_cols[3]:
            st.warning(f"### 🟡 {status_counts['pending']}\n**Pending**")
