# finance-functions
Finance functions for the purpose of efficient portfolio calculation

# Getting Started
1. Instll python 
2. Configure python
```
pip3 install pandas
```

# Quick Guide

### Process a single CSV
```
python month_end_changes.py /path/to/myfile.csv
```

### Process all CSVs in a directory (non-recursive)
```
python month_end_changes.py /path/to/csv_dir
```

### Recurse into subfolders and send outputs to a separate directory
```
python month_end_changes.py /path/to/csv_dir --recursive --output-dir /path/to/out_dir
```

#### Require an 'Adj. Close' match strictly (no fallback to 'Close')
```
python month_end_changes.py /path/to/csv_dir --no-fallback-close
```

