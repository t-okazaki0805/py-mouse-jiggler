"""長時間の作業やプレゼンテーション時のPCスリープ・画面ロックを防止するマウス監視スクリプト。"""

from dataclasses import dataclass
import logging
import math
import random
import time
import pyautogui

# ===== 設定パラメータ =====
MAX_MONITORING_DURATION_SEC = 8 * 3600      # 最大監視時間（8時間）
POLLING_INTERVAL_SEC = 5                    # マウス位置のチェック間隔（秒）
IDLE_TIMEOUT_SEC = 3 * 60                   # 無操作と判定するまでの待機時間（3分）
STATUS_LOG_INTERVAL_SEC = 5 * 60            # 状況表示ログの出力間隔（5分）
MOUSE_MOVEMENT_THRESHOLD_PX = 20            # 意図的な操作とみなす移動距離の閾値（ピクセル）

# --- マウス微動（ジグラー）設定 ---
JIGGLE_REPEAT_COUNT = 6                     # 左右に振る往復回数
JIGGLE_MAX_OFFSET_X_PX = 35                 # 左右に振る最大振幅（X軸ピクセル）
JIGGLE_MIN_OFFSET_X_PX = 10                 # 左右に振る最小振幅（X軸ピクセル）
JIGGLE_MAX_OFFSET_Y_PX = 2                  # 上下の微小なブレ幅（Y軸ピクセル）
JIGGLE_STEP_MIN_DURATION_SEC = 0.1          # 1回の移動ステップの最小所要時間（秒）
JIGGLE_STEP_MAX_DURATION_SEC = 0.18         # 1回の移動ステップの最大所要時間（秒）
RETURN_TO_ORIGIN_DURATION_SEC = 0.1         # 元位置への復帰移動時間（秒）
KEEPALIVE_KEY = "shift"                     # アイドルタイマーリセット用に送信するキー
SCREEN_CORNER_SAFETY_MARGIN_PX = 10         # フェイルセーフ誤爆を防ぐ画面端マージン（ピクセル）
# ========================

# 安全機能（マウスを画面四隅に移動させると緊急停止するFailSafeを明示的に有効化）
pyautogui.FAILSAFE = True

# 標準ロギングの設定（時刻フォーマットを自動付与）
logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(message)s", datefmt="%H:%M:%S")


@dataclass
class MonitoringState:
    """監視ループ内で保持・更新する状態データクラス"""

    baseline_cursor_position: pyautogui.Point
    last_activity_timestamp: float
    last_status_log_timestamp: float

    def reset_activity(self, current_timestamp: float, current_position: pyautogui.Point) -> None:
        """ユーザー操作または擬似操作を検知した際にアクティビティ状態をリセットする"""
        self.last_activity_timestamp = current_timestamp
        self.baseline_cursor_position = current_position


def simulate_user_activity() -> pyautogui.Point:
    """無操作検知時に画面スリープ・ロックを防ぐ擬似操作（微動＋キー入力）を実行し復帰位置を返す"""
    logging.info("無操作を検知したため、マウスを左右に振ります。")
    original_cursor_position = pyautogui.position()
    screen_width_px, screen_height_px = pyautogui.size()

    max_x_px = screen_width_px - SCREEN_CORNER_SAFETY_MARGIN_PX
    max_y_px = screen_height_px - SCREEN_CORNER_SAFETY_MARGIN_PX

    for _ in range(JIGGLE_REPEAT_COUNT):
        offset_x_px = random.randint(JIGGLE_MIN_OFFSET_X_PX, JIGGLE_MAX_OFFSET_X_PX) * random.choice([-1, 1])
        offset_y_px = random.randint(-JIGGLE_MAX_OFFSET_Y_PX, JIGGLE_MAX_OFFSET_Y_PX)
        step_duration_sec = random.uniform(JIGGLE_STEP_MIN_DURATION_SEC, JIGGLE_STEP_MAX_DURATION_SEC)

        target_x_px = max(SCREEN_CORNER_SAFETY_MARGIN_PX, min(original_cursor_position.x + offset_x_px, max_x_px))
        target_y_px = max(SCREEN_CORNER_SAFETY_MARGIN_PX, min(original_cursor_position.y + offset_y_px, max_y_px))
        pyautogui.moveTo(target_x_px, target_y_px, duration=step_duration_sec, tween=pyautogui.easeInOutQuad)

    pyautogui.moveTo(original_cursor_position, duration=RETURN_TO_ORIGIN_DURATION_SEC, tween=pyautogui.easeInOutQuad)
    pyautogui.press(KEEPALIVE_KEY)
    return original_cursor_position


def log_monitoring_status_if_due(state: MonitoringState, current_timestamp: float) -> None:
    """定期ログの出力判定と表示を行い、最新のログ記録時刻を更新する"""
    if current_timestamp - state.last_status_log_timestamp < STATUS_LOG_INTERVAL_SEC:
        return

    idle_duration_min = int((current_timestamp - state.last_activity_timestamp) // 60)
    logging.info(f"監視中... 連続無操作: {idle_duration_min}分")
    state.last_status_log_timestamp = current_timestamp


def update_monitoring_state(state: MonitoringState) -> None:
    """監視の1サイクルを実行し、操作検知・離席防止・定期ログに応じた最新の状態へ更新する"""
    current_timestamp = time.monotonic()
    current_cursor_position = pyautogui.position()

    # 1. ユーザー手動操作時: 状態をリセットして即座に終了（早期リターン）
    if math.dist(current_cursor_position, state.baseline_cursor_position) >= MOUSE_MOVEMENT_THRESHOLD_PX:
        state.reset_activity(current_timestamp, current_cursor_position)
        return

    # 2. アイドル検知時: 擬似操作を実行して状態をリセットし、即座に終了（早期リターン）
    if current_timestamp - state.last_activity_timestamp >= IDLE_TIMEOUT_SEC:
        restored_position = simulate_user_activity()
        state.reset_activity(time.monotonic(), restored_position)
        return

    # 3. 通常の無操作監視時: 必要に応じて定期ログを出力
    log_monitoring_status_if_due(state, current_timestamp)


def run_idle_prevention_monitor() -> None:
    """スリープ防止監視全体のライフサイクルを管理・実行する"""
    logging.info(f"動作を開始します。{IDLE_TIMEOUT_SEC // 60}分間マウス操作がない場合は、左右にランダムに振ります。")
    logging.info("停止するには Ctrl+C を押すか、マウスを画面四隅のいずれかに移動してください。")

    initial_timestamp = time.monotonic()
    state = MonitoringState(
        baseline_cursor_position=pyautogui.position(),
        last_activity_timestamp=initial_timestamp,
        last_status_log_timestamp=initial_timestamp,
    )

    while time.monotonic() - initial_timestamp < MAX_MONITORING_DURATION_SEC:
        time.sleep(POLLING_INTERVAL_SEC)
        update_monitoring_state(state)

    logging.info("最大監視時間に達したため、終了します。")


if __name__ == "__main__":
    try:
        run_idle_prevention_monitor()
    except (KeyboardInterrupt, pyautogui.FailSafeException):
        logging.info("ユーザーによって処理が中断されました。終了します。")
