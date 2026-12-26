import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const ScreenTimeGuardApp());
}

class ScreenTimeGuardApp extends StatelessWidget {
  const ScreenTimeGuardApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Quản Lý Thời Gian',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorSchemeSeed: Colors.deepPurple,
        useMaterial3: true,
      ),
      home: const GuardControlScreen(),
    );
  }
}

class GuardControlScreen extends StatefulWidget {
  const GuardControlScreen({super.key});

  @override
  State<GuardControlScreen> createState() => _GuardControlScreenState();
}

class _GuardControlScreenState extends State<GuardControlScreen>
    with WidgetsBindingObserver {
  static const _channel =
      MethodChannel('com.example.screen_time_guard/control');

  final _pinController = TextEditingController(text: '1234');
  final _tokenController = TextEditingController();
  final _minutesController = TextEditingController(text: '30');

  bool _hasOverlayPerm = false;
  bool _isRunning = false;
  bool _isLocked = false;
  int _remainingSeconds = 0;
  Timer? _refreshTimer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _loadInitialState();
    _refreshTimer = Timer.periodic(
      const Duration(seconds: 1),
      (_) => _pollStatus(),
    );
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _refreshTimer?.cancel();
    _pinController.dispose();
    _tokenController.dispose();
    _minutesController.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _checkPermission();
      _pollStatus();
    }
  }

  Future<void> _checkPermission() async {
    try {
      final granted =
          await _channel.invokeMethod<bool>('checkOverlayPermission') ?? false;
      if (mounted) setState(() => _hasOverlayPerm = granted);
    } catch (_) {}
  }

  Future<void> _loadInitialState() async {
    await _checkPermission();
    try {
      final data = await _channel.invokeMapMethod<String, dynamic>('getStatus');
      if (data != null && mounted) {
        setState(() {
          _isRunning = data['isRunning'] == true;
          _isLocked = data['isLocked'] == true;
          _remainingSeconds = (data['remainingSeconds'] as int?) ?? 0;
          final savedPin = data['pin'] as String?;
          final savedToken = data['botToken'] as String?;
          if (savedPin != null && savedPin.isNotEmpty) {
            _pinController.text = savedPin;
          }
          if (savedToken != null && savedToken.isNotEmpty) {
            _tokenController.text = savedToken;
          }
        });
      }
    } catch (_) {}
  }

  Future<void> _pollStatus() async {
    try {
      final data = await _channel.invokeMapMethod<String, dynamic>('getStatus');
      if (data != null && mounted) {
        setState(() {
          _isRunning = data['isRunning'] == true;
          _isLocked = data['isLocked'] == true;
          _remainingSeconds = (data['remainingSeconds'] as int?) ?? 0;
        });
      }
    } catch (_) {}
  }

  Future<void> _startGuard() async {
    await _checkPermission();
    if (!_hasOverlayPerm) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Vui lòng cấp quyền "Hiển thị trên ứng dụng khác" trước!'),
        ),
      );
      await _channel.invokeMethod('requestOverlayPermission');
      return;
    }

    final pin = _pinController.text.trim();
    final mins = int.tryParse(_minutesController.text.trim()) ?? 30;
    if (pin.length < 4) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Mã PIN phải có ít nhất 4 chữ số!')),
      );
      return;
    }

    await _channel.invokeMethod('startGuard', {
      'pin': pin,
      'botToken': _tokenController.text.trim(),
      'minutes': mins > 0 ? mins : 1,
    });
    await _pollStatus();
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('Đã bật giám sát: $mins phút!')),
    );
  }

  Future<void> _promptStopGuard() async {
    final inputCtrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Nhập mã PIN để tắt giám sát'),
        content: TextField(
          controller: inputCtrl,
          keyboardType: TextInputType.number,
          obscureText: true,
          decoration: const InputDecoration(labelText: 'Mã PIN quản trị'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Hủy'),
          ),
          FilledButton(
            onPressed: () {
              if (inputCtrl.text.trim() == _pinController.text.trim()) {
                Navigator.pop(ctx, true);
              } else {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text('Sai mã PIN!')),
                );
              }
            },
            child: const Text('Xác nhận'),
          ),
        ],
      ),
    );

    if (ok == true) {
      await _channel.invokeMethod('stopGuard');
      await _pollStatus();
    }
  }

  String _formatTime(int totalSec) {
    final m = totalSec ~/ 60;
    final s = totalSec % 60;
    return '${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Quản Lý Thời Gian Xem Máy'),
        centerTitle: true,
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            color: _isRunning ? Colors.deepPurple.shade50 : Colors.grey.shade100,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                children: [
                  Text(
                    _isRunning
                        ? (_isLocked ? 'ĐANG KHÓA MÀN HÌNH' : 'ĐANG GIÁM SÁT')
                        : 'CHƯA KÍCH HOẠT',
                    style: TextStyle(
                      fontWeight: FontWeight.bold,
                      fontSize: 16,
                      color: _isLocked ? Colors.red : Colors.deepPurple,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    _formatTime(_remainingSeconds),
                    style: const TextStyle(
                      fontSize: 42,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                  const Text('Thời gian sử dụng còn lại'),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: Icon(
                    _hasOverlayPerm ? Icons.check_circle : Icons.warning,
                    color: _hasOverlayPerm ? Colors.green : Colors.orange,
                  ),
                  title: const Text('1. Quyền hiển thị đè lên app khác'),
                  subtitle: Text(
                    _hasOverlayPerm
                        ? 'Đã cấp quyền (Sẵn sàng khóa)'
                        : 'Bắt buộc để khóa không cho mở app khác',
                  ),
                  trailing: TextButton(
                    onPressed: () =>
                        _channel.invokeMethod('requestOverlayPermission'),
                    child: const Text('Cấp quyền'),
                  ),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(Icons.battery_saver, color: Colors.blue),
                  title: const Text('2. Tắt tối ưu hóa pin (Chạy ngầm)'),
                  subtitle: const Text('Chọn "Không hạn chế" để không bị tắt'),
                  trailing: TextButton(
                    onPressed: () =>
                        _channel.invokeMethod('requestBatteryOptimization'),
                    child: const Text('Mở cài đặt'),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text(
                    'Cấu hình khóa & Điều khiển từ xa',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _minutesController,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Thời gian cho phép (phút)',
                      border: OutlineInputBorder(),
                      prefixIcon: Icon(Icons.timer),
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _pinController,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(
                      labelText: 'Mã PIN mở khóa tại chỗ (4-6 số)',
                      border: OutlineInputBorder(),
                      prefixIcon: Icon(Icons.lock),
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _tokenController,
decoration: const InputDecoration(
labelText: 'Telegram Bot Token (từ @BotFather)',
hintText: '7123456789:AAH...',
border: OutlineInputBorder(),
prefixIcon: Icon(Icons.send),
),
),
const SizedBox(height: 8),
const Text(
'Lệnh nhắn cho Bot Telegram từ máy khác:\n'
'• /unlock 30  (Mở khóa và thêm 30 phút)\n'
'• /lock  (Khóa máy ngay lập tức)\n'
'• /status  (Xem thời gian còn lại)',
style: TextStyle(fontSize: 13, color: Colors.black54),
),
const SizedBox(height: 16),
FilledButton.icon(
onPressed: _startGuard,
icon: const Icon(Icons.play_arrow),
label: const Text('Bắt đầu / Cập nhật thời gian'),
),
if (_isRunning) ...[
const SizedBox(height: 8),
OutlinedButton.icon(
onPressed: _promptStopGuard,
icon: const Icon(Icons.stop),
label: const Text('Tắt giám sát (Cần PIN)'),
),
],
],
),
),
),
],
),
);
}
}
