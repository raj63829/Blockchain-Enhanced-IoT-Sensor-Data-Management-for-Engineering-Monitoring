import os, json, pickle, tempfile
import numpy as np
import pandas as pd

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib import messages
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .models import Dataset, MLResult, BlockchainRecord, PredictionLog, EthereumRecord
from .forms import RegisterForm, PredictionForm
from .ml_models import (
    load_dataset, get_dataset_stats, run_all_algorithms,
    build_blockchain_for_dataset, predict_status, NUMERIC_FEATURES,
    STATUS_ORDER, THRESHOLDS
)
from .blockchain_service import get_service as get_eth_service

DATASET_PATH = str(settings.PRELOADED_DATASET)
_MODEL_CACHE = {}   # in-process cache so we don't retrain on every prediction


# ── helpers ───────────────────────────────────────────────────────────────────

def _get_or_create_dataset(user):
    ds, created = Dataset.objects.get_or_create(
        user=user, is_preloaded=True,
        defaults={'name': 'IoT Blockchain Sensor Dataset (1000 rows)',
                  'rows': 1000, 'columns': 10}
    )
    if created:
        bc = build_blockchain_for_dataset(DATASET_PATH, ds.id)
        BlockchainRecord.objects.create(dataset=ds, **bc)
    return ds


def _model_key(user_id, dataset_id):
    return f'u{user_id}_d{dataset_id}'


def _train_and_cache(user, ds):
    key = _model_key(user.id, ds.id)
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]

    df = load_dataset(DATASET_PATH)
    results, best_model, scaler, le, feat_names, feat_imp = run_all_algorithms(df)

    # Save ML results to DB (clear old ones first)
    MLResult.objects.filter(user=user, dataset=ds).delete()
    for r in results:
        MLResult.objects.create(
            user=user, dataset=ds,
            algorithm=r['key'],
            accuracy=r['accuracy'],
            precision=r['precision'],
            recall=r['recall'],
            f1_score=r['f1'],
            cm_json=json.dumps(r['cm']),
        )

    bundle = dict(model=best_model, scaler=scaler, le=le,
                  feat_names=feat_names, feat_imp=feat_imp, results=results)
    _MODEL_CACHE[key] = bundle
    return bundle


# ── auth pages ────────────────────────────────────────────────────────────────

def home(request):
    return render(request, 'home.html')


def register_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f'Welcome, {user.username}! Account created successfully.')
            return redirect('dashboard')
    else:
        form = RegisterForm()
    return render(request, 'register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            messages.success(request, f'Welcome back, {form.get_user().username}!')
            return redirect('dashboard')
    else:
        form = AuthenticationForm()
    return render(request, 'login.html', {'form': form})


def logout_view(request):
    logout(request)
    return redirect('home')


# ── dashboard ─────────────────────────────────────────────────────────────────

@login_required
def dashboard(request):
    ds   = _get_or_create_dataset(request.user)
    df   = load_dataset(DATASET_PATH)
    stats = get_dataset_stats(df)
    bc   = BlockchainRecord.objects.filter(dataset=ds).first()
    ml_results = MLResult.objects.filter(user=request.user, dataset=ds)
    best = ml_results.order_by('-accuracy').first()
    best_metrics = None
    ml_summary_rows = []

    if best:
        best_metrics = {
            'accuracy': round(best.accuracy * 100, 2),
            'precision': round(best.precision * 100, 2),
            'recall': round(best.recall * 100, 2),
            'f1_score': round(best.f1_score * 100, 2),
        }

    for r in ml_results:
        ml_summary_rows.append({
            'obj': r,
            'accuracy_pct': round(r.accuracy * 100, 2),
            'f1_pct': round(r.f1_score * 100, 2),
        })

    return render(request, 'dashboard.html', {
        'ds': ds, 'stats': stats, 'bc': bc,
        'ml_results': ml_results, 'best': best,
        'best_metrics': best_metrics, 'ml_summary_rows': ml_summary_rows,
        'status_labels': json.dumps(stats['status_dist']['labels']),
        'status_values': json.dumps(stats['status_dist']['values']),
        'loc_status_json': json.dumps(stats['loc_status']),
        'sensor_latest': stats['sensor_latest'],
    })


# ── data explorer ─────────────────────────────────────────────────────────────

@login_required
def data_explorer(request):
    ds   = _get_or_create_dataset(request.user)
    df   = load_dataset(DATASET_PATH)
    stats = get_dataset_stats(df)

    # Filters
    location_filter = request.GET.get('location', '')
    sensor_filter   = request.GET.get('sensor', '')
    status_filter   = request.GET.get('status', '')

    filtered = df.copy()
    if location_filter:
        filtered = filtered[filtered['location'] == location_filter]
    if sensor_filter:
        filtered = filtered[filtered['sensor_id'] == sensor_filter]
    if status_filter:
        filtered = filtered[filtered['status'] == status_filter]

    preview_html = filtered.head(50).to_html(
        classes='data-table', index=False, border=0,
        formatters={c: lambda x: f'{x:.3f}' for c in NUMERIC_FEATURES}
    )

    return render(request, 'data_explorer.html', {
        'ds': ds, 'stats': stats, 'preview': preview_html,
        'total_filtered': len(filtered),
        'locations': stats['loc_status']['locations'],
        'sensors': sorted(df['sensor_id'].unique().tolist()),
        'location_filter': location_filter,
        'sensor_filter': sensor_filter,
        'status_filter': status_filter,
    })


# ── run algorithms ────────────────────────────────────────────────────────────

@login_required
def run_algorithms(request):
    ds = _get_or_create_dataset(request.user)
    try:
        _train_and_cache(request.user, ds)
        messages.success(request, '✅ All 4 algorithms trained successfully on 1000-row dataset!')
    except Exception as e:
        messages.error(request, f'Training error: {e}')
    return redirect('results')


# ── results ───────────────────────────────────────────────────────────────────

@login_required
def results(request):
    ds  = _get_or_create_dataset(request.user)
    key = _model_key(request.user.id, ds.id)

    ml_results = MLResult.objects.filter(user=request.user, dataset=ds).order_by('-accuracy')
    if not ml_results.exists():
        messages.warning(request, 'No results yet — running algorithms now…')
        _train_and_cache(request.user, ds)
        ml_results = MLResult.objects.filter(user=request.user, dataset=ds).order_by('-accuracy')

    best = ml_results.first()
    cm_data = json.loads(best.cm_json) if best else []
    best_metrics = None
    result_rows = []

    if best:
        best_metrics = {
            'accuracy': round(best.accuracy * 100, 2),
            'precision': round(best.precision * 100, 2),
            'recall': round(best.recall * 100, 2),
            'f1_score': round(best.f1_score * 100, 2),
        }

    for i, r in enumerate(ml_results, start=1):
        result_rows.append({
            'obj': r,
            'rank': i,
            'accuracy_pct': round(r.accuracy * 100, 2),
            'precision_pct': round(r.precision * 100, 2),
            'recall_pct': round(r.recall * 100, 2),
            'f1_pct': round(r.f1_score * 100, 2),
        })

    # Feature importance from cache
    feat_imp = []
    if key in _MODEL_CACHE:
        feat_imp = _MODEL_CACHE[key].get('feat_imp', [])

    algo_names = [r.get_algorithm_display() for r in ml_results]
    accuracies  = [round(r.accuracy  * 100, 2) for r in ml_results]
    precisions  = [round(r.precision * 100, 2) for r in ml_results]
    recalls     = [round(r.recall    * 100, 2) for r in ml_results]
    f1_scores   = [round(r.f1_score  * 100, 2) for r in ml_results]

    feat_labels = [f[0][:20] for f in feat_imp]
    feat_values = [round(float(f[1]) * 100, 2) for f in feat_imp]

    return render(request, 'results.html', {
        'ds': ds, 'ml_results': ml_results, 'best': best,
        'best_metrics': best_metrics, 'result_rows': result_rows,
        'cm_data_json':    json.dumps(cm_data),
        'label_names_json': json.dumps(STATUS_ORDER),
        'algo_names_json': json.dumps(algo_names),
        'accuracies_json': json.dumps(accuracies),
        'precisions_json': json.dumps(precisions),
        'recalls_json':    json.dumps(recalls),
        'f1_scores_json':  json.dumps(f1_scores),
        'feat_labels_json': json.dumps(feat_labels),
        'feat_values_json': json.dumps(feat_values),
    })


# ── visualizations ────────────────────────────────────────────────────────────

@login_required
def visualizations(request):
    ds    = _get_or_create_dataset(request.user)
    df    = load_dataset(DATASET_PATH)
    stats = get_dataset_stats(df)

    # Correlation matrix
    corr = df[NUMERIC_FEATURES].corr().round(3)
    corr_data = {
        'labels': NUMERIC_FEATURES,
        'values': corr.values.tolist(),
    }

    # Per-sensor average readings
    sensor_avg = df.groupby('sensor_id')[NUMERIC_FEATURES].mean().round(3).reset_index()
    sensor_avg_json = {
        'sensors': sensor_avg['sensor_id'].tolist(),
    }
    for col in NUMERIC_FEATURES:
        sensor_avg_json[col] = sensor_avg[col].tolist()

    # Box plot data (min, q1, median, q3, max) per feature
    box_data = {}
    for col in NUMERIC_FEATURES:
        q = df[col].quantile([0, 0.25, 0.5, 0.75, 1.0]).round(3).tolist()
        box_data[col] = {'min': q[0], 'q1': q[1], 'median': q[2], 'q3': q[3], 'max': q[4]}

    return render(request, 'visualizations.html', {
        'ds': ds, 'stats': stats,
        'status_labels': json.dumps(stats['status_dist']['labels']),
        'status_values': json.dumps(stats['status_dist']['values']),
        'ts_json':        json.dumps(stats['timeseries']),
        'corr_json':      json.dumps(corr_data),
        'sensor_avg_json': json.dumps(sensor_avg_json),
        'loc_status_json': json.dumps(stats['loc_status']),
        'box_data_json':  json.dumps(box_data),
        'numeric_features': NUMERIC_FEATURES,
    })


# ── prediction ────────────────────────────────────────────────────────────────

@login_required
def prediction(request):
    ds  = _get_or_create_dataset(request.user)
    key = _model_key(request.user.id, ds.id)

    if key not in _MODEL_CACHE:
        _train_and_cache(request.user, ds)

    bundle = _MODEL_CACHE[key]
    pred_result = confidence = None
    recent_preds = PredictionLog.objects.filter(user=request.user).order_by('-created_at')[:10]

    if request.method == 'POST':
        form = PredictionForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            pred_result, confidence = predict_status(
                bundle['model'], bundle['scaler'], bundle['le'],
                bundle['feat_names'], cd
            )
            PredictionLog.objects.create(
                user=request.user, result=pred_result,
                confidence=confidence or 0, **cd
            )
            recent_preds = PredictionLog.objects.filter(user=request.user).order_by('-created_at')[:10]
    else:
        form = PredictionForm()

    return render(request, 'prediction.html', {
        'form': form,
        'pred_result': pred_result,
        'confidence': confidence,
        'recent_preds': recent_preds,
        'thresholds': THRESHOLDS,
    })


# ── blockchain ────────────────────────────────────────────────────────────────

@login_required
def blockchain_view(request):
    ds  = _get_or_create_dataset(request.user)
    bc  = BlockchainRecord.objects.filter(dataset=ds).first()
    eth = get_eth_service()
    eth_status = eth.get_status()
    recent_eth_records = EthereumRecord.objects.all().order_by('-created_at')[:10]
    return render(request, 'blockchain.html', {
        'ds': ds, 'bc': bc,
        'eth_status': eth_status,
        'recent_eth_records': recent_eth_records,
    })


# ── Ethereum API views ────────────────────────────────────────────────────────

@login_required
def eth_status(request):
    """
    GET /blockchain/eth/status/
    Returns JSON with Ethereum node connection info.
    Mirrors hello-eth getContract() status check.
    """
    eth = get_eth_service()
    status = eth.get_status()
    return JsonResponse(status)


@login_required
@require_POST
def eth_store_record(request):
    """
    POST /blockchain/eth/store/
    Stores an IoT prediction to the Ethereum smart contract.
    Body (JSON or form): prediction_log_id  (optional)
                         sensor_id, location, status, confidence (optional overrides)
    """
    eth = get_eth_service()

    # Parse request body
    try:
        body = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        body = request.POST.dict()

    pred_log_id = body.get('prediction_log_id')
    pred_log    = None

    # Prefer to read everything from a saved PredictionLog row
    if pred_log_id:
        pred_log = PredictionLog.objects.filter(id=pred_log_id, user=request.user).first()

    if pred_log:
        sensor_id  = pred_log.sensor_id
        location   = pred_log.location
        status_val = pred_log.result
        confidence = pred_log.confidence or 0
        # include local blockchain hash for cross-chain provenance
        ds = _get_or_create_dataset(request.user)
        bc = BlockchainRecord.objects.filter(dataset=ds).first()
        block_hash = bc.block_hash if bc else ''
    else:
        sensor_id  = body.get('sensor_id',  'SENSOR_001')
        location   = body.get('location',   'Bridge_A')
        status_val = body.get('status',     'NORMAL')
        confidence = float(body.get('confidence', 0))
        block_hash = body.get('block_hash', '')

    result = eth.store_iot_data(
        sensor_id=sensor_id,
        location=location,
        status=status_val,
        confidence=confidence,
        block_hash=block_hash,
    )

    # Persist the outcome in EthereumRecord
    eth_record = EthereumRecord.objects.create(
        prediction_log   = pred_log,
        tx_hash          = result.get('tx_hash') or '',
        contract_address = eth.contract_address or '',
        ipfs_cid         = result.get('ipfs_cid') or '',
        stored_data_json = json.dumps(result.get('payload', {})),
        status           = 'confirmed' if result['success'] else
                           ('offline'  if 'not connected' in (result.get('error') or '').lower()
                            else 'failed'),
        error_message    = result.get('error') or '',
    )

    return JsonResponse({
        'success':        result['success'],
        'tx_hash':        result.get('tx_hash'),
        'ipfs_cid':       result.get('ipfs_cid'),
        'eth_record_id':  eth_record.id,
        'status':         eth_record.status,
        'error':          result.get('error'),
        'payload':        result.get('payload'),
    })
