"""ML Blueprint — REST API for predictive analytics.

Endpoints:
  POST /ml/train                — retrain all models on current data
  GET  /ml/status               — model registry + row counts
  GET  /ml/forecast             — revenue forecast (?periods=3&product=X&region=Y)
  GET  /ml/demand               — demand prediction (?product=X&region=Y&month=YYYY-MM)
  GET  /ml/anomalies            — regional anomaly Z-scores
  GET  /ml/segments             — product lifecycle segments
  GET  /ml/insights             — combined analytics brief

All endpoints require a logged-in session (via auth.required_login decorator
pattern used by other blueprints).
"""
import logging

from flask import Blueprint, jsonify, request, session

from services.rbac_decorators import login_required

logger = logging.getLogger(__name__)

ml_bp = Blueprint("ml", __name__, url_prefix="/ml")


def _tenant() -> str:
    return session.get("user", "default")


def _ml():
    from extensions import ml_service
    return ml_service


@ml_bp.route("/train", methods=["POST"])
@login_required
def train():
    result = _ml().train_all(_tenant())
    return jsonify(result)


@ml_bp.route("/status", methods=["GET"])
@login_required
def status():
    result = _ml().get_model_status(_tenant())
    return jsonify(result)


@ml_bp.route("/forecast", methods=["GET"])
@login_required
def forecast():
    periods = int(request.args.get("periods", 3))
    product = request.args.get("product") or None
    region = request.args.get("region") or None
    result = _ml().forecast_revenue(_tenant(), periods=periods, product=product, region=region)
    return jsonify(result)


@ml_bp.route("/demand", methods=["GET"])
@login_required
def demand():
    product = request.args.get("product", "")
    region = request.args.get("region", "")
    month = request.args.get("month") or None
    if not product or not region:
        return jsonify({"error": "Both 'product' and 'region' query params are required."}), 400
    result = _ml().predict_demand(_tenant(), product=product, region=region, target_month=month)
    return jsonify(result)


@ml_bp.route("/anomalies", methods=["GET"])
@login_required
def anomalies():
    result = _ml().detect_anomalies(_tenant())
    return jsonify(result)


@ml_bp.route("/segments", methods=["GET"])
@login_required
def segments():
    result = _ml().segment_products(_tenant())
    return jsonify(result)


@ml_bp.route("/insights", methods=["GET"])
@login_required
def insights():
    result = _ml().get_ml_insights(_tenant())
    return jsonify(result)
