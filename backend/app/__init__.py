"""
Tenonderã Backend - Flask应用工厂
"""

import os
import warnings

# 抑制 multiprocessing resource_tracker 的警告（来自第三方库如 transformers）
# 需要在所有其他导入之前设置
warnings.filterwarnings("ignore", message=".*resource_tracker.*")

from flask import Flask, request, send_from_directory, abort
from flask_cors import CORS

from .config import Config
from .utils.logger import setup_logger, get_logger


def create_app(config_class=Config):
    """Flask应用工厂函数"""
    app = Flask(__name__, static_folder=None)
    app.config.from_object(config_class)
    
    # 设置JSON编码：确保中文直接显示（而不是 \uXXXX 格式）
    # Flask >= 2.3 使用 app.json.ensure_ascii，旧版本使用 JSON_AS_ASCII 配置
    if hasattr(app, 'json') and hasattr(app.json, 'ensure_ascii'):
        app.json.ensure_ascii = False
    
    # 设置日志
    logger = setup_logger('tenondera')
    
    # 只在 reloader 子进程中打印启动信息（避免 debug 模式下打印两次）
    is_reloader_process = os.environ.get('WERKZEUG_RUN_MAIN') == 'true'
    debug_mode = app.config.get('DEBUG', False)
    should_log_startup = not debug_mode or is_reloader_process
    
    if should_log_startup:
        logger.info("=" * 50)
        logger.info("Tenonderã Backend 启动中...")
        logger.info("=" * 50)
    
    # 启用CORS
    cors_origins = [origin.strip() for origin in os.environ.get('CORS_ORIGINS', '').split(',') if origin.strip()]
    if cors_origins:
        CORS(app, resources={r"/api/*": {"origins": cors_origins}})
    
    # Sessions, account bootstrap and backend ownership checks.
    from .auth import install_auth
    install_auth(app)
    from .capacity import install_capacity
    install_capacity(app)

    # 注册模拟进程清理函数（确保服务器关闭时终止所有模拟进程）
    from .services.simulation_runner import SimulationRunner
    SimulationRunner.register_cleanup()
    if should_log_startup:
        logger.info("已注册模拟进程清理函数")
    
    # 请求日志中间件
    @app.before_request
    def log_request():
        logger = get_logger('tenondera.request')
        logger.debug(f"请求: {request.method} {request.path}")
        # Do not log JSON bodies: requests can contain private simulation data.
    
    @app.after_request
    def log_response(response):
        logger = get_logger('tenondera.request')
        logger.debug(f"响应: {response.status_code}")
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.headers.setdefault('X-Frame-Options', 'DENY')
        response.headers.setdefault('Content-Security-Policy', "frame-ancestors 'none'")
        if request.path.startswith('/api/'):
            response.headers.setdefault('Cache-Control', 'no-store')
        return response
    
    # 注册蓝图
    from .api import graph_bp, simulation_bp, report_bp
    app.register_blueprint(graph_bp, url_prefix='/api/graph')
    app.register_blueprint(simulation_bp, url_prefix='/api/simulation')
    app.register_blueprint(report_bp, url_prefix='/api/report')
    from .api.getangiru_bridge import getangiru_bp
    app.register_blueprint(getangiru_bp)
    from .api.native_simulation import native_sim_bp
    app.register_blueprint(native_sim_bp, url_prefix='/api/native-simulation')
    from .api.security_audit import security_audit_bp
    app.register_blueprint(security_audit_bp, url_prefix='/api/security-audit')
    from .api.security_exercise import security_exercise_bp
    app.register_blueprint(security_exercise_bp, url_prefix='/api/security-exercises')
    
    # Resume saved ontology tasks after a web worker restart.
    from .services.ontology_queue import start_worker
    start_worker()

    # One persistent-process worker reads signed, already-approved Ñandutest
    # metadata every five minutes. It never performs a target network check.
    from .services.security_telemetry_worker import start_security_telemetry_worker
    start_security_telemetry_worker(Config.UPLOAD_FOLDER)

    # 健康检查
    @app.route('/health')
    def health():
        return {'status': 'ok', 'service': 'Tenonderã Backend'}
    
    # Serve the built Vue app from the same origin as /api; Vite is for local development.
    frontend_dist = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../frontend/dist'))

    @app.route('/', defaults={'path': ''})
    @app.route('/<path:path>')
    def serve_spa(path):
        if path.startswith('api/') or path == 'health':
            abort(404)
        if path:
            target = os.path.join(frontend_dist, path)
            if os.path.isfile(target):
                return send_from_directory(frontend_dist, path)
            if path.startswith('assets/') or '.' in os.path.basename(path):
                abort(404)
        return send_from_directory(frontend_dist, 'index.html')

    if should_log_startup:
        logger.info("Tenonderã Backend 启动完成")
    
    return app

