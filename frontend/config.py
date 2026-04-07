"""
Frontend configuration and constants
"""

# API Configuration
BACKEND_URL = "http://localhost:8000"
API_TIMEOUT = 300  # seconds (5 minutes for database extraction operations)

# Page Configuration
PAGE_TITLE = "Data Profiling System"
PAGE_ICON = "📊"
LAYOUT = "wide"
INITIAL_SIDEBAR_STATE = "expanded"

# Page Names
PAGES = {
    "RELATIONAL": "Multi-Table DB",
    "UPLOAD": "📤 Upload Dataset",
    "REPORTS": "📊 View Reports",
    "AI_ANALYSIS": "🤖 AI Quality Analysis",
    "ADQA": "🔍 ADQA Recommendations",
    "TRANSFORM": "🔧 Transform Data",
    "COMPARE": "📈 Compare Results",
    # "RELATIONAL": "🔗 Multi-Table DB"  # NEW: Relational features
}

# Styling
CSS_STYLES = """
<style>
    .main-header {
        text-align: center;
        padding: 2rem 0;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        border-radius: 15px;
        margin-bottom: 2rem;
        box-shadow: 0 4px 6px rgba(0,0,0,0.1);
    }
    .main-header h1 {
        color: white;
        font-size: 2.8rem;
        margin: 0;
        font-weight: 700;
    }
    .main-header p {
        color: #f0f0f0;
        font-size: 1.2rem;
        margin: 0.5rem 0 0 0;
    }
    
    .metric-card {
        background: white;
        padding: 1.5rem;
        border-radius: 10px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        border-left: 4px solid #667eea;
        margin: 0.5rem 0;
    }
    
    .metric-card h3 {
        color: #667eea;
        margin: 0 0 0.5rem 0;
        font-size: 0.9rem;
        text-transform: uppercase;
        letter-spacing: 1px;
    }
    
    .metric-card .value {
        font-size: 2rem;
        font-weight: bold;
        color: #333;
    }
    
    .status-excellent {
        background: #10b981;
        color: white;
        padding: 0.5rem 1rem;
        border-radius: 20px;
        font-weight: 600;
        display: inline-block;
    }
    
    .status-good {
        background: #f59e0b;
        color: white;
        padding: 0.5rem 1rem;
        border-radius: 20px;
        font-weight: 600;
        display: inline-block;
    }
    
    .status-poor {
        background: #ef4444;
        color: white;
        padding: 0.5rem 1rem;
        border-radius: 20px;
        font-weight: 600;
        display: inline-block;
    }
    
    .dataframe th {
        background-color: #667eea !important;
        color: white !important;
        font-weight: 600;
        text-align: left;
        padding: 12px;
    }
    
    .file-details {
        font-size: 0.75rem;
        color: #555;
        margin: 0.25rem 0;
    }
    
    .file-details strong {
        color: #333;
        font-weight: 600;
    }
    
    .dataframe td {
        padding: 10px;
        border-bottom: 1px solid #e5e7eb;
    }
    
    .dataframe tr:hover {
        background-color: #f3f4f6;
    }
    
    .info-box {
        background: #e0e7ff;
        border-left: 4px solid #667eea;
        padding: 1rem;
        border-radius: 5px;
        margin: 1rem 0;
    }
    
    .success-box {
        background: #d1fae5;
        border-left: 4px solid #10b981;
        padding: 1rem;
        border-radius: 5px;
        margin: 1rem 0;
    }
</style>
"""

# File Upload Configuration
SUPPORTED_FILE_TYPES = ["csv", "xlsx", "xls", "db"]
MAX_FILE_SIZE_MB = 100

# Display Configuration
MAX_DATASETS_IN_SIDEBAR = 10
DEFAULT_TABLE_ROWS = 100
