"""
ML pipeline tailored for:
  Columns: timestamp, sensor_id, location, temperature_c, vibration_g,
           pressure_kpa, humidity_percent, structural_stress_mpa,
           battery_percent, status
  Target : status  (NORMAL / WARNING / CRITICAL)
"""
import hashlib, time, json
import numpy as np
import pandas as pd
import warnings
warnings.filterwarnings('ignore')

from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.svm import SVC
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score,
    f1_score, confusion_matrix, classification_report
)

# ── Column constants ──────────────────────────────────────────────────────────
NUMERIC_FEATURES = [
    'temperature_c', 'vibration_g', 'pressure_kpa',
    'humidity_percent', 'structural_stress_mpa', 'battery_percent'
]
CATEGORICAL_FEATURES = ['sensor_id', 'location']
DROP_COLS = ['timestamp']          # not useful for ML
TARGET_COL = 'status'
STATUS_ORDER = ['NORMAL', 'WARNING', 'CRITICAL']

# Sensor threshold reference (for UI display)
THRESHOLDS = {
    'temperature_c':         {'normal': (0, 35),   'warning': (35, 40),  'critical': (40, 999)},
    'vibration_g':           {'normal': (0, 0.6),  'warning': (0.6, 0.8),'critical': (0.8, 999)},
    'pressure_kpa':          {'normal': (95, 115),  'warning': (85, 95),  'critical': (0, 85)},
    'humidity_percent':      {'normal': (30, 75),   'warning': (75, 85),  'critical': (85, 999)},
    'structural_stress_mpa': {'normal': (0, 60),    'warning': (60, 90),  'critical': (90, 999)},
    'battery_percent':       {'normal': (40, 100),  'warning': (20, 40),  'critical': (0, 20)},
}


def load_dataset(path):
    df = pd.read_csv(path, parse_dates=['timestamp'])
    return df


def get_dataset_stats(df):
    status_counts = df[TARGET_COL].value_counts()
    stats = {
        'rows': len(df),
        'columns': len(df.columns),
        'sensors': df['sensor_id'].nunique(),
        'locations': df['location'].unique().tolist(),
        'date_range': {
            'start': str(df['timestamp'].min())[:16],
            'end':   str(df['timestamp'].max())[:16],
        },
        'missing': int(df.isnull().sum().sum()),
        'status_dist': {
            'labels': status_counts.index.tolist(),
            'values': status_counts.values.tolist(),
        },
        'numeric_stats': df[NUMERIC_FEATURES].describe().round(3).to_dict(),
    }

    # Per-location status counts
    loc_status = df.groupby(['location', TARGET_COL]).size().unstack(fill_value=0)
    stats['loc_status'] = {
        'locations': loc_status.index.tolist(),
        'normal':   loc_status.get('NORMAL',   pd.Series(0, index=loc_status.index)).tolist(),
        'warning':  loc_status.get('WARNING',  pd.Series(0, index=loc_status.index)).tolist(),
        'critical': loc_status.get('CRITICAL', pd.Series(0, index=loc_status.index)).tolist(),
    }

    # Per-sensor latest reading
    latest = df.sort_values('timestamp').groupby('sensor_id').last().reset_index()
    stats['sensor_latest'] = latest[['sensor_id','location','temperature_c','vibration_g',
                                      'pressure_kpa','structural_stress_mpa',
                                      'battery_percent', TARGET_COL]].to_dict('records')

    # Time-series data (resample hourly averages for charts)
    ts = df.set_index('timestamp')[NUMERIC_FEATURES].resample('6h').mean().round(3).reset_index()
    ts_out = {'timestamps': ts['timestamp'].dt.strftime('%m/%d %H:%M').tolist()}
    for col in NUMERIC_FEATURES:
        ts_out[col] = ts[col].tolist()
    stats['timeseries'] = ts_out

    return stats


def prepare_features(df):
    """Encode and scale features, return X, y, scaler, label_encoder, feature_names."""
    df = df.copy()
    df = df.drop(columns=DROP_COLS, errors='ignore')

    # Encode target
    le_target = LabelEncoder()
    le_target.fit(STATUS_ORDER)
    y = le_target.transform(df[TARGET_COL])

    # Drop target
    X_raw = df.drop(columns=[TARGET_COL])

    # One-hot categorical
    X_enc = pd.get_dummies(X_raw, columns=CATEGORICAL_FEATURES, drop_first=False)

    # Scale
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_enc)

    return X_scaled, y, scaler, le_target, list(X_enc.columns)


def run_all_algorithms(df):
    X, y, scaler, le_target, feat_names = prepare_features(df)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    algorithms = {
        'lr':  ('Logistic Regression',    LogisticRegression(max_iter=1000, random_state=42, C=1.0)),
        'dt':  ('Decision Tree',           DecisionTreeClassifier(max_depth=8, random_state=42)),
        'rf':  ('Random Forest',           RandomForestClassifier(n_estimators=150, random_state=42)),
        'svm': ('Support Vector Machine',  SVC(kernel='rbf', probability=True, random_state=42)),
    }

    results = []
    best = {'accuracy': -1, 'model': None}

    for key, (name, model) in algorithms.items():
        model.fit(X_train, y_train)
        y_pred = model.predict(X_test)

        acc  = float(accuracy_score(y_test, y_pred))
        prec = float(precision_score(y_test, y_pred, average='weighted', zero_division=0))
        rec  = float(recall_score(y_test, y_pred, average='weighted', zero_division=0))
        f1   = float(f1_score(y_test, y_pred, average='weighted', zero_division=0))
        cm   = confusion_matrix(y_test, y_pred).tolist()
        report = classification_report(y_test, y_pred,
                                        target_names=le_target.classes_,
                                        output_dict=True, zero_division=0)

        results.append({
            'key': key, 'name': name,
            'accuracy': round(acc, 4),
            'precision': round(prec, 4),
            'recall': round(rec, 4),
            'f1': round(f1, 4),
            'cm': cm,
            'report': report,
            'model': model,
        })

        if acc > best['accuracy']:
            best = {'accuracy': acc, 'model': model, 'key': key, 'name': name}

    # Feature importance (Random Forest)
    rf_model = next(r['model'] for r in results if r['key'] == 'rf')
    importances = rf_model.feature_importances_
    feat_imp = sorted(zip(feat_names, importances), key=lambda x: x[1], reverse=True)[:12]

    return results, best['model'], scaler, le_target, feat_names, feat_imp


def predict_status(model, scaler, le_target, feat_names, input_dict):
    """
    input_dict keys: temperature_c, vibration_g, pressure_kpa,
                     humidity_percent, structural_stress_mpa, battery_percent,
                     sensor_id (str), location (str)
    """
    # Build a single-row df matching training feature names
    row = {col: 0.0 for col in feat_names}
    for k, v in input_dict.items():
        if k in row:
            row[k] = v
        # handle one-hot cols
        ohe_key = f'sensor_id_{v}' if k == 'sensor_id' else f'location_{v}' if k == 'location' else None
        if ohe_key and ohe_key in row:
            row[ohe_key] = 1.0

    X = scaler.transform([list(row.values())])
    pred_enc = model.predict(X)[0]
    label = le_target.inverse_transform([pred_enc])[0]
    proba = model.predict_proba(X)[0] if hasattr(model, 'predict_proba') else None
    confidence = round(float(proba[pred_enc]) * 100, 1) if proba is not None else None
    return label, confidence


# ── Blockchain simulation ─────────────────────────────────────────────────────

def compute_hash(index, prev_hash, timestamp, data_hash):
    raw = f"{index}|{prev_hash}|{timestamp}|{data_hash}"
    return hashlib.sha256(raw.encode()).hexdigest()


def build_blockchain_for_dataset(file_path, dataset_id):
    with open(file_path, 'rb') as f:
        data_hash = hashlib.sha256(f.read()).hexdigest()
    ts = str(int(time.time()))
    prev = '0' * 64
    bh = compute_hash(dataset_id, prev, ts, data_hash)
    return {
        'block_index':   dataset_id,
        'block_hash':    bh,
        'previous_hash': prev,
        'data_hash':     data_hash,
        'merkle_root':   hashlib.sha256(data_hash.encode()).hexdigest(),
        'nonce':         int(bh[:8], 16) % 100000,
    }
