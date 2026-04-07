"""
API Client for backend communication
"""
import requests
from typing import Dict, Any, Optional, List
from pathlib import Path
from config import BACKEND_URL, API_TIMEOUT


class APIClient:
    """Centralized API client for all backend communications"""
    
    def __init__(self, base_url: str = BACKEND_URL, timeout: int = API_TIMEOUT):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
    
    def _make_request(self, method: str, endpoint: str, **kwargs) -> requests.Response:
        """Make HTTP request with proper error handling"""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        timeout = kwargs.pop('timeout', self.timeout)
        
        try:
            response = requests.request(method, url, timeout=timeout, **kwargs)
            return response
        except requests.exceptions.Timeout:
            raise TimeoutError(f"Request to {url} timed out after {timeout} seconds")
        except requests.exceptions.RequestException as e:
            raise ConnectionError(f"Failed to connect to {url}: {str(e)}")
    
    # ==================== HEALTH & INFO ====================
    
    def check_health(self) -> Dict[str, Any]:
        """Check backend health status"""
        response = self._make_request('GET', '/', timeout=2)
        return response.json() if response.status_code == 200 else {}
    
    def get(self, endpoint: str, **kwargs) -> Dict[str, Any]:
        """Generic GET request to any endpoint"""
        response = self._make_request('GET', endpoint, **kwargs)
        return response.json() if response.status_code == 200 else {}
    
    def post(self, endpoint: str, **kwargs) -> Dict[str, Any]:
        """Generic POST request to any endpoint"""
        response = self._make_request('POST', endpoint, **kwargs)
        response.raise_for_status()
        return response.json()
    
    # ==================== DATASET OPERATIONS ====================
    
    def get_datasets(self) -> Dict[str, Any]:
        """Get list of all available datasets"""
        response = self._make_request('GET', '/datasets')
        return response.json() if response.status_code == 200 else {'datasets': []}
    
    def upload_dataset(self, file_path: str, filename: str, enable_profiling: bool = True, tables: list = None) -> Dict[str, Any]:
        """
        Upload a dataset file to the backend
        Args:
            file_path: Path to the file to upload
            filename: Name of the file
            enable_profiling: Whether to enable profiling on upload
        Returns:
            Response data with dataset_name and status
        """
        with open(file_path, 'rb') as f:
            files = {'file': (filename, f)}
            if tables:
                # Manually build query string for repeated tables param, and use the correct endpoint path
                from urllib.parse import urlencode, quote_plus
                query = [('enable_profiling', str(enable_profiling).lower())]
                for t in tables:
                    query.append(('tables', t))
                query_string = urlencode(query, doseq=True, quote_via=quote_plus)
                endpoint = f'/upload/upload?{query_string}'
                response = self._make_request('POST', endpoint, files=files, timeout=300)
            else:
                params = {'enable_profiling': enable_profiling}
                response = self._make_request('POST', '/upload/upload', files=files, params=params, timeout=300)
        if response.status_code != 200:
            # Try to get detailed error message from backend
            try:
                error_detail = response.json().get('detail', response.text)
            except:
                error_detail = response.text
            raise requests.exceptions.HTTPError(
                f"{response.status_code} Error: {error_detail}",
                response=response
            )
        return response.json()
    
    def get_dataset_summary(self, dataset_name: str) -> Dict[str, Any]:
        """Get summary statistics for a dataset"""
        response = self._make_request('GET', f'/summary/{dataset_name}', timeout=30)
        response.raise_for_status()
        return response.json()
    
    def get_dataset_data(self, dataset_name: str, limit: int = 10000) -> Dict[str, Any]:
        """Get actual data from a dataset"""
        response = self._make_request('GET', f'/get-dataset-data/{dataset_name}', params={'limit': limit}, timeout=30)
        response.raise_for_status()
        return response.json()
    
    def delete_dataset(self, dataset_name: str) -> Dict[str, Any]:
        """Delete a dataset"""
        response = self._make_request('DELETE', f'/delete/{dataset_name}')
        response.raise_for_status()
        return response.json()
    
    # ==================== PROFILING OPERATIONS ====================
    
    def generate_profile_html(self, dataset_name: str, minimal: bool = False, explorative: bool = True) -> str:
        """
        Get URL for HTML profiling report
        
        Args:
            dataset_name: Name of the dataset
            minimal: Whether to generate minimal report
            explorative: Whether to include correlations
        
        Returns:
            Full URL to HTML report
        """
        params = f"?minimal={str(minimal).lower()}&explorative={str(explorative).lower()}"
        return f"{self.base_url}/profile/{dataset_name}/html{params}"
    
    def save_profiling_report(self, dataset_name: str, minimal: bool = False, explorative: bool = True) -> Dict[str, Any]:
        """
        Generate and save profiling report
        
        Args:
            dataset_name: Name of the dataset
            minimal: Whether to generate minimal report
            explorative: Whether to include correlations
        
        Returns:
            Response data with statistics and report info
        """
        params = {'minimal': minimal, 'explorative': explorative}
        response = self._make_request('POST', f'/profile/{dataset_name}', params=params, timeout=180)
        response.raise_for_status()
        
        result = response.json()
        
        # Extract the actual filename and path from the backend response
        json_file_path = result.get('json_file_path', '')
        if json_file_path:
            # Convert absolute path to relative path for display
            filename = Path(json_file_path).name
        else:
            filename = f"{dataset_name}_profile.json"
        
        # Format the response to match what the frontend expects
        return {
            'success': result.get('success', True),
            'filename': filename,
            'file_path': json_file_path if json_file_path else f"report_results/{dataset_name}_profile.json",
            'table_name': result.get('table_name'),
            'statistics': result.get('statistics'),
            'message': result.get('message'),
            'json_saved': result.get('json_saved', False)
        }
    
    def profile_database(self, dataset_name: str, minimal: bool = False, explorative: bool = True) -> Dict[str, Any]:
        """
        Generate profiling report for SQLite database (all tables sequentially)
        
        Args:
            dataset_name: Name of the database file (without extension)
            minimal: Whether to generate minimal report
            explorative: Whether to include correlations
        
        Returns:
            Response data with profiling results for all tables merged into one JSON
        """
        params = {'minimal': minimal, 'explorative': explorative}
        response = self._make_request('POST', f'/profile/database/{dataset_name}', params=params, timeout=600)
        response.raise_for_status()
        return response.json()
    
    # ==================== AI ANALYSIS OPERATIONS ====================
    
    def analyze_data_quality(self, dataset_name: str) -> Dict[str, Any]:
        """
        Analyze data quality using AI
        
        Args:
            dataset_name: Name of the dataset
        
        Returns:
            AI analysis results with quality metrics
        """
        response = self._make_request('POST', f'/analyze/{dataset_name}', timeout=180)
        response.raise_for_status()
        return response.json()
    
    def analyze_database_quality(self, db_profile_path: str, db_schema_path: str) -> Dict[str, Any]:
        """
        Analyze SQLite database quality using AI from profiling and schema metadata.
        Performs per-table independent analysis with schema context.
        
        Args:
            db_profile_path: Path to db_ydata_profile_*.json file
            db_schema_path: Path to db_schema_*.json file
        
        Returns:
            Table-wise AI analysis results with quality insights
        """
        params = {
            'db_profile_path': db_profile_path,
            'db_schema_path': db_schema_path
        }
        response = self._make_request('POST', '/ai-analyze-database', params=params, timeout=300)
        response.raise_for_status()
        return response.json()
    
    # ==================== ADQA RECOMMENDATIONS ====================
    
    def generate_recommendations(self, dataset_name: str, use_cache: bool = True) -> Dict[str, Any]:
        """
        Generate ADQA recommendations
        
        Args:
            dataset_name: Name of the dataset
            use_cache: Whether to use cached results if available
        
        Returns:
            Recommendations with transformations and quality predictions
        """
        endpoint = f'/generate-recommendations/{dataset_name}'
        if not use_cache:
            endpoint += '?use_cache=false'
        
        response = self._make_request('POST', endpoint, timeout=180)
        response.raise_for_status()
        return response.json()
    
    def force_generate_recommendations(self, dataset_name: str) -> Dict[str, Any]:
        """Force regenerate recommendations (bypass cache)"""
        return self.generate_recommendations(dataset_name, use_cache=False)
    
    # ==================== TRANSFORMATION OPERATIONS ====================
    
    def apply_transformation(
        self,
        dataset_name: str,
        transformation_code: str,
        transformation_type: str = "custom"
    ) -> Dict[str, Any]:
        """
        Apply transformation to dataset
        
        Args:
            dataset_name: Name of the dataset
            transformation_code: Python code for transformation
            transformation_type: Type of transformation
        
        Returns:
            Transformation result with new dataset name
        """
        payload = {
            'dataset_name': dataset_name,
            'transformation_code': transformation_code,
            'transformation_type': transformation_type
        }
        response = self._make_request('POST', '/transform', json=payload, timeout=180)
        response.raise_for_status()
        return response.json()
    
    def apply_all_transformations(self, dataset_name: str, transformations: List[str]) -> Dict[str, Any]:
        """
        Apply all recommended transformations
        
        Args:
            dataset_name: Name of the dataset
            transformations: List of transformation codes
        
        Returns:
            Result with final transformed dataset name
        """
        payload = {
            'dataset_name': dataset_name,
            'transformations': transformations
        }
        response = self._make_request('POST', '/transform-all', json=payload, timeout=300)
        response.raise_for_status()
        return response.json()
