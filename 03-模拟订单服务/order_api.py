"""
栖野露营装备店 · 模拟订单查询服务（作品集演示用）

用途：给 Dify Chatflow 的「HTTP 请求」节点提供一个可调用的订单接口，
      让“查订单 / 查物流 / 查退款进度”这条分支真的能查到数据。

启动：
    python order_api.py
    （默认监听 0.0.0.0:8765；可用环境变量 PORT 改端口）

接口：
    GET /health                         健康检查
    GET /v1/orders/<order_id>           查询订单
        请求头 X-User-Id 必填（演示用户：u_1001）
        演示订单：2506120001（已签收）、2506120002（已发货）
        别人的订单：2506120003（属于 u_2002，用 u_1001 查会返回 403）

自检（不开外部终端也能验证接口是否正常）：
    python order_api.py --selftest

说明：为了在 Dify 里最省事，所有业务错误也返回 HTTP 200，用 JSON 里的 code 区分
      （0 成功 / 401 未传身份 / 403 无权查看 / 404 订单不存在）。
      真实项目应返回对应的 HTTP 状态码，并接入真实登录态与订单库。
"""

import json
import os
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "8765"))

# ---------------------------------------------------------------- 演示数据
ORDERS = {
    "2506120001": {
        "order_id": "2506120001",
        "user_id": "u_1001",
        "status": "已签收",
        "created_at": "2026-12-11 10:23",
        "items": [
            {"name": "云杉 2 人速开帐篷（SY-2P）", "qty": 1, "price": 399},
            {"name": "银线充气防潮垫（YX-R28）", "qty": 1, "price": 129},
        ],
        "items_total": 528,
        "shipping_fee": 0,
        "discount": 0,
        "paid": 528,
        "logistics": {
            "carrier": "中通",
            "tracking_no": "ZT7310882456",
            "status": "已签收",
            "latest": "2026-12-13 15:42 已签收，签收人：本人",
            "signed_at": "2026-12-13 15:42",
        },
        "after_sale": {
            "type": "无",
            "status": "无",
            "note": "签收次日起 7 天内（至 2026-12-20）可申请七天无理由退货；本单已包邮，无理由退货需扣除原寄出运费 8 元。",
        },
    },
    "2506120002": {
        "order_id": "2506120002",
        "user_id": "u_1001",
        "status": "已发货",
        "created_at": "2026-12-14 19:40",
        "items": [
            {"name": "暖丘 羽绒睡袋（WQ-D800）", "qty": 1, "price": 459},
        ],
        "items_total": 459,
        "shipping_fee": 0,
        "discount": 0,
        "paid": 459,
        "logistics": {
            "carrier": "中通",
            "tracking_no": "ZT7310998877",
            "status": "运输中",
            "latest": "2026-12-15 08:10 已到达杭州转运中心，预计 12-16 送达",
            "signed_at": None,
        },
        "after_sale": {
            "type": "无",
            "status": "无",
            "note": "订单已发货，暂不支持修改地址或取消；签收后可按退换货流程处理。",
        },
    },
    "2506120003": {
        "order_id": "2506120003",
        "user_id": "u_2002",
        "status": "已签收",
        "created_at": "2026-12-08 14:05",
        "items": [
            {"name": "萤火 营地灯（YH-18）", "qty": 1, "price": 79},
            {"name": "青石 折叠椅（QS-C120）", "qty": 1, "price": 119},
        ],
        "items_total": 198,
        "shipping_fee": 8,
        "discount": 0,
        "paid": 206,
        "logistics": {
            "carrier": "圆通",
            "tracking_no": "YT8822334455",
            "status": "已签收",
            "latest": "2026-12-10 11:20 已签收，签收人：前台",
            "signed_at": "2026-12-10 11:20",
        },
        "after_sale": {
            "type": "退货退款",
            "status": "退款中",
            "applied_at": "2026-12-14 09:10",
            "note": "商家已签收退回商品，验收通过后 1–3 个工作日原路退回，预计 2026-12-16 前到账。",
        },
    },
}


# ---------------------------------------------------------------- 业务处理
def query_order(order_id, user_id):
    """返回 (code, message, data)。code 0 为成功。"""
    if not user_id:
        return 401, "缺少用户身份，请在请求头 X-User-Id 中传入用户 ID", None
    order = ORDERS.get(order_id)
    if order is None:
        return 404, "订单不存在，请核对订单号是否为 10 位数字", None
    if order["user_id"] != user_id:
        # 不返回订单的任何字段，避免泄露他人信息
        return 403, "无权查看该订单：该订单不属于当前用户", None
    return 0, "ok", order


class Handler(BaseHTTPRequestHandler):
    server_version = "QiyieOrderAPI/1.0"

    def _send(self, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]

        if path == "/health":
            self._send({"code": 0, "message": "ok", "data": {"service": "qiyie-order-api"}})
            return

        if path.startswith("/v1/orders/"):
            order_id = path[len("/v1/orders/"):].strip("/")
            user_id = (self.headers.get("X-User-Id") or "").strip()
            code, message, data = query_order(order_id, user_id)
            self._send({"code": code, "message": message, "data": data})
            return

        self._send({"code": 404, "message": "接口不存在", "data": None})

    def log_message(self, fmt, *args):
        # 精简日志：方法 + 路径 + 状态码
        sys.stdout.write("[order-api] %s %s\n" % (self.command, self.path))
        sys.stdout.flush()


# ---------------------------------------------------------------- 自检
def selftest():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(path, user_id=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path))
        if user_id is not None:
            req.add_header("X-User-Id", user_id)
        with urllib.request.urlopen(req, timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))

    cases = [
        ("本人查已签收订单", call("/v1/orders/2506120001", "u_1001"), 0, "2506120001"),
        ("本人查已发货订单", call("/v1/orders/2506120002", "u_1001"), 0, "2506120002"),
        ("查别人的订单", call("/v1/orders/2506120003", "u_1001"), 403, None),
        ("不存在的订单", call("/v1/orders/9999999999", "u_1001"), 404, None),
        ("不传身份", call("/v1/orders/2506120001"), 401, None),
    ]
    ok = True
    for name, res, expect_code, expect_id in cases:
        passed = res["code"] == expect_code and (
            expect_id is None or (res["data"] and res["data"]["order_id"] == expect_id)
        )
        ok = ok and passed
        print(("[PASS] " if passed else "[FAIL] ") + name + " -> code=%s" % res["code"])
    server.shutdown()
    print("自检结果：" + ("全部通过" if ok else "存在失败"))
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    print("=" * 52)
    print("栖野模拟订单查询服务已启动")
    print("本地地址: http://127.0.0.1:%d" % PORT)
    print("Dify 本地 Docker 部署请填: http://host.docker.internal:%d" % PORT)
    print("健康检查: http://127.0.0.1:%d/health" % PORT)
    print("演示身份: X-User-Id = u_1001，订单 2506120001 / 2506120002")
    print("按 Ctrl+C 停止")
    print("=" * 52)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
