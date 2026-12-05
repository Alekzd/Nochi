# Nochi

Thanh thông báo nổi cạnh trên màn hình (Upper-Center Floating Bar) cho Windows 10/11. Nochi hoạt động hoàn toàn độc lập, không bắt buộc cài đặt T3 Code hay bất kỳ công cụ AI nào.

## Tính năng chính

- **SYSTEM**: Giám sát CPU, RAM, dung lượng ổ đĩa (`C:\`) và tốc độ mạng tải xuống/tải lên theo thời gian thực.
- **DEVICES**: Theo dõi pin thiết bị ngoại vi qua Bluetooth Classic/BLE, USB/HID (chuột không dây CompX), XInput (tay cầm) và thiết bị Apple USB; phát hiện thụ động dongle bàn phím 2.4G mà không can thiệp I/O.
- **PASS**: Bộ tạo mật khẩu ngẫu nhiên chuẩn Proton tích hợp sẵn.
- **AGENTS & QUOTA (tùy chọn)**: Tự động nhận diện các phiên AI cục bộ (Antigravity, Codex CLI, Claude Code, T3 Code) nếu có trên máy. Nếu không có công cụ AI, Nochi tự động ẩn các mục AI để vận hành ở chế độ phần cứng thuần túy.

## Cài đặt 1-Click

Chạy file `install_nochi.bat` (không cần quyền Administrator):

- Tự động dò tìm Python >= 3.10 có `tkinter`, bỏ qua Microsoft Store stub (`WindowsApps`).
- Nếu máy chưa có Python đạt chuẩn, tự động cài Python 3.12 ở phạm vi người dùng (`--scope user`) qua `winget --source winget` hoặc trình cài đặt chính thức từ `python.org` (tải qua TLS 1.2 và kiểm tra chữ ký Authenticode `CN=Python Software Foundation`).
- Tạo môi trường ảo cô lập `.venv\` và cài đặt thư viện từ `requirements.txt` (`pillow>=11.0.0`, `pystray>=0.19.5`), có cơ chế fallback sang `--user` nếu `.venv` bị chặn chính sách.
- Sinh biểu tượng `nochi.ico`, tạo shortcut `Nochi.lnk` trên Desktop và Start Menu, sau đó khởi chạy Nochi.

Các tham số tùy chọn khi gọi `install_nochi.bat` hoặc `setup_nochi.ps1`:

| Tham số | Mô tả |
| --- | --- |
| `-NoLaunch` | Cài đặt môi trường và shortcut nhưng không mở ứng dụng ngay |
| `-OfflineDir <đường_dẫn>` | Chỉ định thư mục chứa các file `.whl` để cài đặt ngoại tuyến |
| `-PythonInstallerSha256 <hash>` | Kiểm chứng thêm mã băm SHA-256 cho bộ cài Python tải từ `python.org` |
| `-EnableAutostart` | Bật tự khởi chạy cùng Windows |
| `-CreateDesktopShortcut:$false` | Bỏ qua tạo shortcut ngoài Desktop |
| `-CreateStartMenuShortcut:$false` | Bỏ qua tạo shortcut trong Start Menu |

## Khởi chạy và Gỡ cài đặt

- **Khởi chạy**: Mở `launch_nochi.bat` hoặc dùng shortcut `Nochi` trên Desktop / Start Menu. Launcher tự động ưu tiên theo thứ tự: `Nochi.exe` -> `dist\Nochi.exe` -> `.venv\Scripts\pythonw.exe` -> Python hệ thống có đủ `tkinter`/`PIL`/`pystray`. Nếu thiếu Python hoặc thư viện, launcher tự gọi `install_nochi.bat`.
- **Gỡ cài đặt**: Chạy `uninstall_nochi.bat` để dừng tiến trình Nochi đang chạy trong thư mục hiện tại, xóa khóa tự khởi chạy trong Registry (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`), xóa các shortcut tại Startup/Desktop/Start Menu và dọn thư mục `.venv\`. Các tệp cấu hình cá nhân (`nochi_config.json`, `nochi_oauth.json`) được giữ nguyên.

## Đóng gói Portable `.exe` và Cài đặt Offline

### Build file `.exe` độc lập

Chạy `build_exe.bat` để đóng gói thành tệp chạy đơn lẻ `dist\Nochi.exe` bằng PyInstaller (`>=6.0.0`, không yêu cầu máy đích cài sẵn Python). Script tự tạo `.venv\` qua `install_nochi.bat -NoLaunch` và tự cài PyInstaller nếu chưa có.

### Cài đặt trên máy không có Internet (Offline)

1. Trên máy có mạng, tải các gói `.whl` của `pillow` và `pystray` vào thư mục `wheels\` đặt cạnh `setup_nochi.ps1` (ví dụ: `pip download -r requirements.txt -d wheels`).
2. Sao chép thư mục `Nochi` sang máy đích và chạy `install_nochi.bat` (script tự phát hiện thư mục `wheels\`) hoặc truyền `-OfflineDir <đường_dẫn>`.

## Bảng tương thích chế độ hoạt động

| Chế độ | Điều kiện trên máy | Thành phần hoạt động |
| --- | --- | --- |
| Thuần Desktop / Hardware | Chỉ cần Windows 10/11 | Thanh nổi Nochi, SYSTEM (CPU/RAM/C:/Network), DEVICES (pin ngoại vi), PASS (tạo mật khẩu), tùy biến giao diện/đa màn hình |
| Standalone AI CLI / IDE | Có thư mục `~/.gemini`, `~/.codex/auth.json`, hoặc `~/.claude/.credentials.json` | Toàn bộ tính năng Hardware + đọc quota/trạng thái Antigravity, Codex CLI, Claude Code |
| T3 Code | Có `~/.t3/userdata/settings.json` và `statev2.sqlite` | Toàn bộ tính năng trên + theo dõi danh sách `providerInstances` và các tác vụ agent đang chạy từ T3 Code |

## Cấu hình OAuth tùy chọn (`nochi_oauth.json`)

Nochi không lưu khóa OAuth cứng trong mã nguồn. Nếu muốn bật tính năng tự làm mới (refresh) token cho tài khoản Antigravity độc lập:

1. Sao chép tệp mẫu [nochi_oauth.example.json](nochi_oauth.example.json) thành `nochi_oauth.json` (tệp này đã được đưa vào `.gitignore`).
2. Điền giá trị `client_id` và `client_secret` hợp lệ vào `nochi_oauth.json`, hoặc thiết lập biến môi trường `NOCHI_OAUTH_CLIENT_ID` và `NOCHI_OAUTH_CLIENT_SECRET`.
3. Nếu không sử dụng Antigravity hoặc không cần tự refresh token, có thể bỏ qua hoàn toàn bước này.

## Phím tắt và Điều khiển

| Thao tác | Chức năng |
| --- | --- |
| `Alt+Shift+N` | Phím tắt chính để mở hoặc thu gọn bảng Nochi trên màn hình chứa con trỏ |
| ``Alt+` `` | Phím tắt phụ (tự kích hoạt nếu không bị ứng dụng khác chiếm giữ) |
| Hover thanh Nochi | Di chuột lên thanh nổi cạnh trên để mở nhanh chế độ xem trước (bật/tắt tại `Hover: ON/OFF` trong `CFG`) |
| Click ra ngoài bảng | Tự động thu gọn bảng về thanh nổi khi chưa bật `PIN` |
| `PIN` | Giữ bảng luôn mở trên màn hình, bỏ qua tự thu gọn khi click ra ngoài |
| `Esc` | Thu gọn bảng ngay lập tức khi cửa sổ Nochi đang có focus |
| Menu System Tray | Chuột phải biểu tượng khay hệ thống: `Toggle (Alt+Shift+N)`, `Generate Password`, `Sync Quota`, `Rescan Devices`, `Start with Windows`, `Quit` |

## Quyền riêng tư và Bảo mật

- **Chỉ đọc dữ liệu cục bộ**: Cơ sở dữ liệu T3 Code `statev2.sqlite` được mở ở chế độ chỉ đọc (`?mode=ro`); tệp `auth.json` của Codex CLI chỉ làm mới token trên RAM (không ghi đè tệp gốc); `.credentials.json` của Claude Code chỉ đọc.
- **Giám sát bàn phím Zero-IO**: `KeyboardActivityMonitor` chỉ đọc metadata `RID_HEADER` qua Win32 Raw Input để nhận biết hoạt động gõ phím phục vụ cập nhật thiết bị, không đọc nội dung phím bấm (không keylogger) và không mở handle HID tới dongle bàn phím 2.4G.
- **Bảo vệ clipboard cho PASS**: Mật khẩu sao chép từ mục `PASS` áp dụng cơ chế loại trừ khỏi lịch sử clipboard Windows (`Win+V`) và tự động xóa khỏi clipboard sau 45 giây.
- **Siết quyền tệp OAuth cục bộ**: Nếu sử dụng `nochi_oauth.json`, chạy lệnh sau để giới hạn chỉ tài khoản Windows hiện tại được đọc tệp:

```bat
icacls nochi_oauth.json /inheritance:r /grant:r "%USERNAME%:R"
```

- **Không telemetry**: Nochi không thu thập hoặc gửi bất kỳ dữ liệu phân tích nào ra ngoài. Xem chi tiết chính sách bảo mật tại [SECURITY.md](SECURITY.md).

## Khắc phục sự cố

- **Xung đột phím tắt**: Nếu `Alt+Shift+N` hoặc ``Alt+` `` bị phần mềm khác chiếm giữ, hãy đóng ứng dụng gây xung đột hoặc dùng thao tác hover/click thanh Nochi và menu System Tray.
- **Cảnh báo Windows SmartScreen**: Khi chạy `.bat` hoặc `Nochi.exe` tự đóng gói, Windows có thể hiển thị cảnh báo tệp chưa ký chứng chỉ thương mại; chọn `More info` -> `Run anyway` sau khi xác minh mã nguồn cục bộ, hoặc tự build trực tiếp qua `build_exe.bat`.
- **Cài đặt trên máy không có Internet**: Đặt sẵn các tệp `.whl` vào thư mục `wheels\` cạnh `setup_nochi.ps1` rồi chạy `install_nochi.bat`, hoặc truyền tham số `-OfflineDir <đường_dẫn>`.
- **Tạo `.venv` bị chính sách hệ thống chặn**: Chạy qua `install_nochi.bat` (đã truyền `-ExecutionPolicy Bypass`); nếu môi trường vẫn chặn tạo `.venv`, `setup_nochi.ps1` tự động chuyển sang cài thư viện với `--user`.
- **Kiểm tra nhật ký hoạt động**: Xem tệp `nochi.log` trong thư mục cài đặt để chẩn đoán lỗi khởi động, thư viện hoặc thiết bị.

## Cấu hình mẫu và Giấy phép

- Cấu hình giao diện và mô-đun mặc định có thể tham khảo tại [nochi_config.example.json](nochi_config.example.json) (lưu thành `nochi_config.json` hoặc chỉnh trực tiếp trong mục `CFG`).
- Dự án phát hành theo giấy phép MIT, xem chi tiết tại [LICENSE](LICENSE).
