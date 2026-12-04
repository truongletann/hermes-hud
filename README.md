# Hermes HUD

Dashboard cho máy Linux nhỏ (Intel N100, Ubuntu Server 24.04) và màn hình USB Turzx 3,5″. Pillow dựng ảnh trong bộ nhớ. FastAPI nhận trạng thái từ Hermes Agent và phục vụ một trang cài đặt trên mạng LAN. Máy chạy độc lập được; muốn chỉnh từ xa thì ghép với [hud.core47.xyz](https://hud.core47.xyz).

## Cài đặt

Cắm màn hình USB rồi chạy trên máy đó:

```sh
curl -fsSL https://hud.core47.xyz/cai.sh | sudo bash
```

Script tạo người dùng hệ thống `hermes-hud`, tải bản phát hành mới nhất, kiểm tra chữ ký ed25519 bằng khóa nhúng sẵn rồi mới cài vào `/opt/hermes-hud`. Lần cài đầu, file `.env` được tạo với hai khóa ngẫu nhiên. Máy đã cài bản cũ (`turzx-custom.service`) được chuyển sang bố cục mới, giữ nguyên `.env` và giao diện đã lưu.

```sh
systemctl status hermes-hud
journalctl -u hermes-hud -f
sudoedit /opt/hermes-hud/.env && sudo systemctl restart hermes-hud
```

Giữ `SCREEN_REVISION=A` cho Turzx 3,5″ revision A. Chọn `ORIENTATION=LANDSCAPE` nếu muốn xoay ngang. Khi N100, VPS, PC và điện thoại cùng tailnet, đặt `API_HOST` thành địa chỉ IPv4 từ `tailscale ip -4` để chỉ lắng nghe ở địa chỉ Tailscale.

## Dùng độc lập

Mở `http://<IP-của-máy>:8765/settings` và đăng nhập bằng `WEB_USERNAME` và `WEB_PASSWORD` trong `.env`. Khi chưa ghép, trang cho đổi tiêu đề, màu và ẩn từng khối, xem trước ngay rồi bấm **Lưu giao diện**. Mục **Màn hình USB** chỉnh độ sáng và cho màn ngủ hoặc đánh thức, có hiệu lực ngay.

Không muốn máy liên lạc với hub thì đặt `HUB_ENABLED=false`. Khi đó ứng dụng không gọi ra ngoài trừ dịch vụ thời tiết (chỉ khi giao diện có khối thời tiết).

Trang cài đặt dùng HTTP Basic qua HTTP. Truy cập qua Tailscale để mã hóa đường truyền, hoặc qua HTTPS nếu có reverse proxy. Giữ cổng 8765 trong mạng tin cậy.

## Ghép với hub

Máy chưa ghép hiện mã 6 ký tự trên màn LCD và trên trang cài đặt trong 30 phút đầu; nhập mã đó ở hud.core47.xyz. Hết thời gian chờ, bấm **Ghép với hub** trên trang cài đặt để lấy mã mới. Sau khi ghép, giao diện, lịch tắt màn và dữ liệu đẩy từ API được chỉnh ở hub, còn trang LAN chỉ để xem và chỉnh độ sáng. Mất mạng thì máy tiếp tục chạy với cấu hình đã lưu.

## Cập nhật

Bản mới chỉ được cài khi chữ ký khớp khóa công khai trên máy. Mặc định máy tự cập nhật trong khung giờ màn tắt (hoặc 03:00–05:00); bản khẩn cài ngay; có thể tắt tự cập nhật trên hub. Agent chỉ tải gói và đặt yêu cầu; một service chạy quyền root kiểm tra chữ ký lại, cài, kiểm tra `/health` và quay về bản trước nếu bản mới không lên. Chạy lại lệnh cài cũng là cách nâng cấp thủ công.

## Phát triển và phát hành

```sh
bash setup.sh                                   # .venv và .env tại thư mục clone
SIMULATE=true .venv/bin/python main.py          # chạy không cần màn
.venv/bin/python -m pytest -q
.venv/bin/python scripts/gen_fixtures.py --write  # chỉ khi cố ý đổi hình vẽ
bash scripts/release-keygen.sh                  # một lần, tạo khóa ký
bash scripts/release.sh 2.0.0                   # đóng gói, ký, đăng lên hub
```

## Hermes Agent trên Hetzner

Từ VPS trong cùng tailnet, thay địa chỉ N100 và dùng giá trị `API_KEY` của N100. Gửi lại trạng thái định kỳ, kể cả khi nội dung tác vụ giữ nguyên. Với thời hạn mặc định 60 giây, một heartbeat mỗi 20 giây là đủ cho luồng bình thường.

```sh
N100_URL='http://100.x.y.z:8765'
HERMES_HUD_API_KEY='thay-bang-API_KEY-tu-N100'

curl --fail-with-body -sS "$N100_URL/api/status" \
  -H "X-API-Key: $HERMES_HUD_API_KEY" \
  -H 'Content-Type: application/json' \
  --data '{"state":"RUNNING","task":"Đang kiểm tra kết quả sao lưu","meta":{"vps":"CX33","tasks":12}}'
```

Các giá trị `state` gồm `IDLE`, `RUNNING`, `THINKING`, `ERROR` và `OFFLINE`. `meta` nhận giá trị dạng chuỗi, số hoặc boolean. Sau một thời hạn không nhận heartbeat, ứng dụng hiển thị `STALE`. Sau hai thời hạn, ứng dụng hiển thị `OFFLINE`. Một trạng thái mới sẽ cập nhật ngay.

```sh
curl --fail-with-body -sS "$N100_URL/health" -H "X-API-Key: $HERMES_HUD_API_KEY"

curl --fail-with-body -sS "$N100_URL/api/screen/brightness" \
  -H "X-API-Key: $HERMES_HUD_API_KEY" \
  -H 'Content-Type: application/json' \
  --data '{"brightness":50,"power":true}'
```

Dùng `{"power":false}` để ngủ. `/health` cho biết cổng serial hiện tại, revision, thời điểm render và thời điểm gửi thành công sang LCD. Khi dây USB bị rút, API và bản xem trước tiếp tục hoạt động trong lúc ứng dụng tìm lại thiết bị.

## Cấu hình `.env`

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `SERIAL_PORT` | `AUTO` | Nhận diện màn theo ID USB, sau đó thử cổng `ttyACM*` hoặc `ttyUSB*` nếu chỉ tìm được một cổng. Có thể chỉ định đường dẫn ổn định trong `/dev/serial/by-id/`. |
| `SCREEN_REVISION` | `A` | `A`, `B` hoặc `C`. Kiểm tra revision theo [bảng phần cứng upstream](https://github.com/mathoudebine/turing-smart-screen-python/wiki/Hardware-revisions). |
| `ORIENTATION` | `PORTRAIT` | `PORTRAIT` 320×480, hoặc `LANDSCAPE` 480×320 trên màn 3,5″. |
| `BRIGHTNESS` | `45` | Độ sáng ban đầu 0–100. Một số mẫu revision B chỉ hỗ trợ bật/tắt đèn nền. |
| `API_HOST` / `API_PORT` | `0.0.0.0` / `8765` | Địa chỉ và cổng phục vụ API và web. |
| `API_KEY` | Tạo khi cài | Khóa webhook và health, tối thiểu 16 ký tự. |
| `WEB_USERNAME` / `WEB_PASSWORD` | `admin` / tạo khi cài | Tài khoản trang web. Mật khẩu tối thiểu 16 ký tự. |
| `HEARTBEAT_TIMEOUT` | `60` | Số giây trước khi chuyển sang `STALE`. |
| `THEME_PATH` | `data/theme.json` | Giao diện của bản trước 2.0, đọc một lần để tạo giao diện đầu tiên. |
| `HUB_URL` / `HUB_ENABLED` | `https://hud.core47.xyz` / `true` | Hub để ghép máy. `false` tắt hoàn toàn. |
| `DEVICE_NAME` | Tên máy | Tên hiện trên màn và gợi ý khi ghép. |
| `REV_C_HEIGHT` | `800` | Chỉ dành cho màn revision C có độ phân giải gốc 480×480, 480×800 hoặc 480×1920. |
| `SIMULATE` | `false` | Đặt `true` để thử webhook và xem trước UI qua web khi chưa có LCD. |

Nếu cổng chưa xuất hiện, xem `ls -l /dev/serial/by-id/` và log của service. Một số mẫu 3,5″ có nhãn tương tự nhưng dùng giao thức khác. Driver C upstream dành cho các độ phân giải gốc ở bảng trên. App giữ tỉ lệ dashboard và căn giữa trên các màn C.

Driver được lấy từ [turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python/tree/36ebc0a87729d7142bde2d3147e6fad5414bd75f/library/lcd) theo GPL-3.0-or-later. Phần tích hợp chuyển sang import nội bộ, giới hạn thời gian handshake C và chuyển đổi pixel bằng Pillow cùng thư viện chuẩn Python. Font đi kèm trong `assets/fonts/` theo SIL Open Font License.

## Giấy phép

GPL-3.0, xem [LICENSE](LICENSE).
