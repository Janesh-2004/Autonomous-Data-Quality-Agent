"""
Package installation utilities
"""
import subprocess
import sys
import importlib


def auto_install_and_import(package_name: str, import_name: str = None):
    """
    Automatically install and import a package if it's missing.
    
    Args:
        package_name: Name of the package to install (e.g., 'scikit-learn')
        import_name: Name to use for import (e.g., 'sklearn'). If None, uses package_name
    
    Returns:
        The imported module
    """
    if import_name is None:
        import_name = package_name
    
    try:
        return importlib.import_module(import_name)
    except ImportError:
        print(f"📦 Package '{package_name}' not found. Installing...")
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", package_name, "-q"])
            print(f"✅ Successfully installed '{package_name}'")
            return importlib.import_module(import_name)
        except Exception as e:
            print(f"❌ Failed to install '{package_name}': {e}")
            raise ImportError(f"Could not install required package: {package_name}")
