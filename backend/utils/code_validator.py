"""
Code validation and fixing utilities
"""
import ast
import re
from typing import Dict
from openai import AzureOpenAI


def validate_and_fix_code(code: str) -> dict:
    """
    Validate Python code for syntax errors and common issues.
    Attempts to auto-fix common problems.
    
    Args:
        code: Python code string to validate
    
    Returns:
        dict with 'valid' (bool), 'code' (fixed code), 'errors' (list of errors)
    """
    result = {
        'valid': False,
        'code': code,
        'errors': [],
        'warnings': [],
        'fixed': False
    }
    
    if not code or not code.strip():
        result['errors'].append("Code is empty")
        return result
    
    original_code = code
    
    # Fix 1: Remove square brackets around assignments
    code = re.sub(r'\[(\s*df\[.*?\]\s*=.*?)\]', r'\1', code)
    code = re.sub(r'\[(\s*df\.loc\[.*?\]\s*=.*?)\]', r'\1', code)
    
    # Fix 2: Fix malformed df.loc syntax
    code = re.sub(r'\[df\.locdf\[', r'df.loc[df[', code)
    code = re.sub(r'df\.locdf\[', r'df.loc[df[', code)
    
    # Fix 3: Fix missing closing brackets in chained methods
    code = re.sub(r"df\[(['\"])([^'\"]+)\1\.([\w]+)", r"df['\2'].\3", code)
    
    # Fix 4: Categorical assignment issue - move .astype('category') after assignments
    if ".astype('category')" in code and "df.loc[" in code:
        lines = code.split('\n')
        fixed_lines = []
        deferred_categorical = []
        
        for i, line in enumerate(lines):
            if ".astype('category')" in line or '.astype("category")' in line:
                match = re.search(r"df\[['\"](\w+)['\"]\]\s*=", line)
                if match:
                    col_name = match.group(1)
                    line_without_cat = re.sub(r"\.astype\(['\"]category['\"]\)", "", line)
                    fixed_lines.append(line_without_cat)
                    deferred_categorical.append((col_name, i))
                    continue
            
            fixed_lines.append(line)
        
        if deferred_categorical:
            fixed_lines.append("\n# Convert to category after all assignments")
            for col_name, _ in deferred_categorical:
                fixed_lines.append(f"df['{col_name}'] = df['{col_name}'].astype('category')")
            code = '\n'.join(fixed_lines)
            result['warnings'].append("Moved .astype('category') to after assignments to prevent categorical setitem errors")
    
    if code != original_code:
        result['fixed'] = True
        if not result['warnings']:
            result['warnings'].append("Auto-fixed syntax issues")
    
    # Validate syntax
    try:
        ast.parse(code)
        result['valid'] = True
        result['code'] = code
    except SyntaxError as e:
        result['errors'].append(f"Syntax error at line {e.lineno}: {e.msg}")
        result['code'] = code
    except Exception as e:
        result['errors'].append(f"Validation error: {str(e)}")
        result['code'] = code
    
    return result


def fix_code_with_llm(
    failed_code: str,
    error_message: str,
    column_name: str,
    transformation_description: str,
    azure_client: AzureOpenAI,
    df_info: dict = None
) -> dict:
    """
    Use LLM to fix code that failed during execution.
    
    Args:
        failed_code: The Python code that failed
        error_message: The error message from execution
        column_name: The column being transformed
        transformation_description: What the transformation is supposed to do
        azure_client: Azure OpenAI client instance
        df_info: Dict with dataframe info
    
    Returns:
        dict with 'success' (bool), 'fixed_code' (str), 'explanation' (str)
    """
    if not azure_client:
        return {
            'success': False,
            'fixed_code': failed_code,
            'explanation': 'Azure OpenAI client not configured'
        }
    
    df_context = ""
    if df_info:
        df_context = f"""
**DATAFRAME INFORMATION:**
- Shape: {df_info.get('shape', 'Unknown')}
- Columns: {', '.join(df_info.get('columns', [])[:10])}
- Dtypes: {df_info.get('dtypes', {})}
- Column '{column_name}' exists: {df_info.get('column_exists', 'Unknown')}
"""
    
    fix_prompt = f"""You are a Python/Pandas expert fixing data transformation code.

**TASK:** Fix the following code that failed during execution.

**Column:** {column_name}
**Transformation Goal:** {transformation_description}

{df_context}

**FAILED CODE:**
```python
{failed_code}
```

**ERROR MESSAGE:**
{error_message}

**CRITICAL INSTRUCTIONS:**
1. **ALWAYS check if column exists** before using it: `if 'column' in df.columns:`
2. **Handle missing columns gracefully**
3. Provide ONLY corrected Python code (no markdown, no explanations)
4. **DO NOT provide multiple options** - ONE single solution only
5. Code must work with pandas (pd), numpy (np), and df as the DataFrame

**OUTPUT FORMAT:**
Provide ONLY valid Python code, no markdown code blocks, no explanations.
"""
    
    try:
        # Get deployment name from environment
        import os
        deployment_name = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1-mini")
        
        response = azure_client.chat.completions.create(
            model=deployment_name,
            messages=[
                {"role": "system", "content": "You are a Python expert that fixes data transformation code. Output ONLY executable Python code - ONE single solution."},
                {"role": "user", "content": fix_prompt}
            ],
            temperature=0.1,
            max_tokens=1000
        )
        
        fixed_code = response.choices[0].message.content.strip()
        fixed_code = fixed_code.replace('```python', '').replace('```', '').strip()
        
        validation = validate_and_fix_code(fixed_code)
        
        return {
            'success': validation['valid'],
            'fixed_code': validation['code'],
            'explanation': f"LLM fixed the code. Valid: {validation['valid']}",
            'validation_errors': validation.get('errors', [])
        }
    
    except Exception as e:
        import traceback
        return {
            'success': False,
            'fixed_code': failed_code,
            'explanation': f"LLM fix failed: {str(e)}",
            'traceback': traceback.format_exc()
        }
