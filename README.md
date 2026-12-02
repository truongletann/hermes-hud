# Hermes HUD

Dashboard cho Intel N100 chạy Ubuntu Server 24.04 và màn hình USB Turzx 3,5″. Pillow dựng ảnh trong bộ nhớ. FastAPI nhận trạng thái từ Hermes Agent và phục vụ trang chỉnh giao diện trên PC hoặc điện thoại.

## Cài trên N100

1. Cắm màn hình USB rồi clone dự án trên N100. Dùng tài khoản thông thường có quyền `sudo`.

   ```sh
   git clone https://github.com/truongletann/hermes-hud.git
   cd hermes-hud
   ```

2. Chạy lệnh cài đặt. Script tạo môi trường Python, tải driver và font đã ghim phiên bản, rồi tạo `.env` chứa hai khóa ngẫu nhiên ở lần cài đầu.

   ```sh
   bash setup.sh
   nano .env
   ```

3. Giữ `SCREEN_REVISION=A` cho Turzx 3,5″ revision A. Chọn `ORIENTATION=LANDSCAPE` nếu muốn xoay ngang. Khi N100, VPS, PC và điện thoại cùng tailnet, đặt `API_HOST` thành địa chỉ IPv4 từ `tailscale ip -4` trên N100 để chỉ lắng nghe ở địa chỉ Tailscale.
4. Cài và khởi động service. Service dùng nhóm `dialout` để mở cổng serial.

   ```sh
   bash setup.sh --skip-apt --service
   systemctl status turzx-custom
   journalctl -u turzx-custom -f
   ```

   Để chạy trực tiếp bằng `.venv/bin/python main.py`, tài khoản hiện tại cần quyền đọc/ghi cổng serial. Nếu cần, dùng `sudo usermod -aG dialout "$USER"` rồi đăng nhập lại.

## Chỉnh giao diện trên web

Mở `http://<IP-Tailscale-của-N100>:8765/settings` trên PC hoặc điện thoại. Đăng nhập bằng `WEB_USERNAME` và `WEB_PASSWORD` trong `.env`. Các lựa chọn màu nền, màu nhấn, cỡ chữ, hiển thị và thứ tự các khối cập nhật bản xem trước tại chỗ. Bấm **Lưu giao diện** để áp dụng lên LCD và giữ cấu hình cho lần khởi động sau. **Khôi phục mặc định** đưa bản xem trước về cấu hình gốc để bạn kiểm tra trước khi lưu.

Mỗi máy cài từ cùng repo sẽ có mật khẩu, API key, địa chỉ `/settings` và giao diện đã lưu riêng. Dùng địa chỉ của máy cần chỉnh hoặc nhận webhook.

Mục **Màn hình USB** có thanh **Độ sáng** và nút **Cho màn hình ngủ** hoặc **Đánh thức màn hình**. Các lệnh có hiệu lực ngay. Khi dịch vụ khởi động lại, màn hình bật với độ sáng `BRIGHTNESS` từ `.env`.

Trang cài đặt dùng HTTP Basic với mật khẩu riêng. Truy cập qua Tailscale để mã hóa đường truyền, hoặc qua HTTPS nếu có reverse proxy. Giữ cổng 8765 trong mạng tin cậy. `API_HOST=0.0.0.0` lắng nghe trên mọi IPv4 của máy.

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
| `THEME_PATH` | `data/theme.json` | File lưu giao diện, tính từ thư mục dự án nếu là đường dẫn tương đối. |
| `REV_C_HEIGHT` | `800` | Chỉ dành cho màn revision C có độ phân giải gốc 480×480, 480×800 hoặc 480×1920. |
| `SIMULATE` | `false` | Đặt `true` để thử webhook và xem trước UI qua web khi chưa có LCD. |

Nếu cổng chưa xuất hiện, xem `ls -l /dev/serial/by-id/` và log của service. Một số mẫu 3,5″ có nhãn tương tự nhưng dùng giao thức khác. Driver C upstream dành cho các độ phân giải gốc ở bảng trên. App giữ tỉ lệ dashboard và căn giữa trên các màn C.

Driver được lấy từ [turing-smart-screen-python](https://github.com/mathoudebine/turing-smart-screen-python/tree/36ebc0a87729d7142bde2d3147e6fad5414bd75f/library/lcd) theo GPL-3.0-or-later. Phần tích hợp chuyển sang import nội bộ, giới hạn thời gian handshake C và chuyển đổi pixel bằng Pillow cùng thư viện chuẩn Python. Ứng dụng dùng [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) theo SIL Open Font License.
