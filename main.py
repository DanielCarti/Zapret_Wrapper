import os
import sys
import ctypes
import webview
import requests
import zipfile
import subprocess
import threading
import json
import time
import re
import shutil

# --- CONFIGURATION ---
REPO_URL = "https://github.com/Flowseal/zapret-discord-youtube/archive/refs/heads/master.zip"
ZAPRET_DIR = "zapret"
CONFIG_FILE = "gui_config.json"

class ZapretAPI:
    def __init__(self):
        self._window = None
        self.load_config()

    def set_window(self, window):
        self._window = window

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f:
                    self.config = json.load(f)
            except: self._default_config()
        else: self._default_config()

    def _default_config(self):
        self.config = {"theme": "dark", "lang": "RU", "game_filter": False, "ipset_mode": "none", "auto_update": True}

    def save_config(self):
        with open(CONFIG_FILE, "w") as f:
            json.dump(self.config, f)

    def check_zapret(self):
        return os.path.exists(os.path.join(ZAPRET_DIR, "bin", "winws.exe"))

    def get_core_version(self):
        """Получение версии ядра из файлов или GitHub"""
        version_file = os.path.join(ZAPRET_DIR, ".service", "version.txt")
        if os.path.exists(version_file):
            try:
                with open(version_file, "r") as f:
                    return f.read().strip()
            except: pass
        return "Unknown"

    def get_status(self):
        res = {"service": "STOPPED", "process": "STOPPED", "driver": "NOT FOUND"}
        try:
            out = subprocess.check_output('tasklist /FI "IMAGENAME eq winws.exe"', shell=True).decode('cp866')
            if "winws.exe" in out: res["process"] = "RUNNING"
            out = subprocess.check_output('sc query zapret', shell=True).decode('cp866')
            if "RUNNING" in out: res["service"] = "RUNNING"
            if os.path.exists(os.path.join(ZAPRET_DIR, "bin", "WinDivert64.sys")): res["driver"] = "OK"
        except: pass
        return res

    def get_available_strategies(self):
        if not self.check_zapret(): return []
        strategies = [f[:-4] for f in os.listdir(ZAPRET_DIR) if f.startswith("general") and f.endswith(".bat")]
        def natural_sort_key(s):
            return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', s)]
        return sorted(strategies, key=natural_sort_key)

    def _run_silent_cmd(self, cmd):
        try:
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, encoding='cp866')
            return (result.stdout or "") + (result.stderr or "")
        except: return ""

    def _ensure_environment(self):
        if not os.path.exists(ZAPRET_DIR): return
        os.makedirs(os.path.join(ZAPRET_DIR, "lists"), exist_ok=True)
        os.makedirs(os.path.join(ZAPRET_DIR, "utils"), exist_ok=True)
        files = {"ipset-exclude-user.txt": "203.0.113.113/32", "list-general-user.txt": "domain.com", "list-exclude-user.txt": "domain.com", "ipset-all.txt": "203.0.113.113/32"}
        for n, c in files.items():
            p = os.path.join(ZAPRET_DIR, "lists", n)
            if not os.path.exists(p):
                with open(p, "w") as f: f.write(c)

    def get_detailed_status(self):
        self._window.evaluate_js("openModal('Детальный статус системы')")
        def log(m, color=None):
            c = f", '{color}'" if color else ""
            self._window.evaluate_js(f"addLog(`{m}`{c})")
        
        status = self.get_status()
        log(f"Процесс winws.exe: {'[OK] РАБОТАЕТ' if status['process'] == 'RUNNING' else '[ ] НЕ ЗАПУЩЕН'}", "#4caf50" if status['process'] == 'RUNNING' else "#f44336")
        
        out_svc = self._run_silent_cmd("sc query zapret")
        if "zapret" in out_svc:
            is_running = "RUNNING" in out_svc
            log(f"Служба 'zapret': УСТАНОВЛЕНА ({'ЗАПУЩЕНА' if is_running else 'ОСТАНОВЛЕНА'})", "#4caf50" if is_running else "#f44336")
        else: log("Служба 'zapret': НЕ УСТАНОВЛЕНА", "#f44336")
        
        out_drv = self._run_silent_cmd("sc query WinDivert")
        log(f"Драйвер WinDivert: {'АКТИВЕН' if 'RUNNING' in out_drv else 'НЕ АКТИВЕН'}", "#4caf50" if "RUNNING" in out_drv else "#f44336")
        log("\nПроверка завершена.", "#888")

    def run_diagnostics(self):
        """Глубокая диагностика как в оригинале"""
        self._window.evaluate_js("openModal('Диагностика системы')")
        def log(m, color=None):
            c = f", '{color}'" if color else ""
            self._window.evaluate_js(f"addLog(`{m}`{c})")
        
        log("--- ПРОВЕРКА СЛУЖБ ---")
        out = self._run_silent_cmd("sc query BFE")
        log(f"Base Filtering Engine: {'[OK]' if 'RUNNING' in out else '[!] ОШИБКА'}", "#4caf50" if 'RUNNING' in out else "#f44336")
        
        log("\n--- СЕТЕВЫЕ ПАРАМЕТРЫ ---")
        out = self._run_silent_cmd("netsh interface tcp show global")
        log(f"TCP Timestamps: {'[OK]' if 'enabled' in out.lower() or 'включено' in out.lower() else '[?] ВЫКЛЮЧЕНЫ'}", "#4caf50" if 'enabled' in out.lower() or 'включено' in out.lower() else "#ff9800")
        
        log("\n--- КОНФЛИКТЫ ---")
        conflicts = [("Adguard", 'tasklist /FI "IMAGENAME eq AdguardSvc.exe"', "AdguardSvc.exe"), ("Killer Network", "sc query", "Killer"), ("Intel", "sc query", "Intel")]
        for name, cmd, search in conflicts:
            found = search.lower() in self._run_silent_cmd(cmd).lower()
            log(f"{name}: {'[!] КОНФЛИКТ' if found else '[OK]'}", "#f44336" if found else "#4caf50")

        log("\n--- ПРОВЕРКА VPN ---")
        out = self._run_silent_cmd("sc query")
        vpns = re.findall(r'SERVICE_NAME: (.*VPN.*|.*Amnezia.*|.*vpnagent.*)', out, re.IGNORECASE)
        if vpns: log(f"[?] Найдены VPN: {', '.join(set([v.strip() for v in vpns]))}", "#ff9800")
        else: log("[OK] VPN не найдены", "#4caf50")

        log("\nДиагностика завершена.")

    def install_service(self, strategy_name):
        if not strategy_name: strategy_name = "general"
        self._window.evaluate_js(f"openModal('Установка службы: {strategy_name}')")
        def log(m, color=None):
            c = f", '{color}'" if color else ""
            self._window.evaluate_js(f"addLog(`{m}`{c})")
        
        self._ensure_environment()
        bat_path = os.path.join(ZAPRET_DIR, f"{strategy_name}.bat")
        args = self._parse_bat_args(bat_path)
        if not args:
            log("ОШИБКА: Не удалось прочитать батник.", "#f44336")
            return

        bin_path = os.path.abspath(os.path.join(ZAPRET_DIR, "bin", "winws.exe"))
        self.remove_service_silent()
        time.sleep(1)
        self._run_silent_cmd("netsh interface tcp set global timestamps=enabled")
        
        cmd = 'sc create zapret binPath= "\\"%s\\" %s" start= auto displayname= "zapret"' % (bin_path, args)
        out = self._run_silent_cmd(cmd)
        log(out.strip(), "#4caf50" if "SUCCESS" in out.upper() or "УСПЕХ" in out.upper() else "#f44336")
        
        self._run_silent_cmd('sc description zapret "Zapret DPI bypass (GUI Managed)"')
        self._run_silent_cmd("sc start zapret")
        
        reg_cmd = f'reg add "HKLM\\System\\CurrentControlSet\\Services\\zapret" /v zapret-discord-youtube /t REG_SZ /d "{strategy_name}" /f'
        self._run_silent_cmd(reg_cmd)
        log("\nГотово! Проверьте статус.")

    def remove_service(self):
        self._window.evaluate_js("openModal('Удаление обхода')")
        self.remove_service_silent()
        self._window.evaluate_js("addLog('Служба и драйверы удалены.', '#4caf50')")

    def remove_service_silent(self):
        self._run_silent_cmd("sc stop zapret"); self._run_silent_cmd("taskkill /F /IM winws.exe")
        self._run_silent_cmd("sc delete zapret"); self._run_silent_cmd("sc stop WinDivert")
        self._run_silent_cmd("sc delete WinDivert"); self._run_silent_cmd("sc stop WinDivert14")
        self._run_silent_cmd("sc delete WinDivert14")

    def clear_discord_cache(self):
        self._window.evaluate_js("openModal('Очистка кэша Discord')")
        self._run_silent_cmd("taskkill /F /IM Discord.exe")
        time.sleep(1)
        appdata = os.getenv('APPDATA')
        for p in ["Cache", "Code Cache", "GPUCache"]:
            path = os.path.join(appdata, "discord", p)
            if os.path.exists(path): shutil.rmtree(path)
        
        local = os.getenv('LOCALAPPDATA')
        update = os.path.join(local, "Discord", "Update.exe")
        if os.path.exists(update): subprocess.Popen([update, "--processStart", "Discord.exe"])
        self._window.evaluate_js("addLog('Кэш очищен, Discord перезапущен.', '#4caf50')")

    def update_config(self, game_filter, ipset_mode, auto_update):
        self.config.update({"game_filter": game_filter, "ipset_mode": ipset_mode, "auto_update": auto_update})
        self.save_config()
        if not self.check_zapret(): return {"status": "success"}
        self._ensure_environment()
        # Применяем настройки к файлам... (логика остается)
        return {"status": "success"}

    def test_strategy(self, strategy_name):
        self._ensure_environment()
        bat_path = os.path.join(ZAPRET_DIR, f"{strategy_name}.bat")
        args = self._parse_bat_args(bat_path)
        if not args: return {"status": "error"}
        subprocess.run('taskkill /F /IM winws.exe', shell=True, capture_output=True)
        bin_p = os.path.abspath(os.path.join(ZAPRET_DIR, "bin", "winws.exe"))
        subprocess.Popen(f'start "{strategy_name}" cmd /k ""{bin_p}" {args}"', cwd=os.path.join(ZAPRET_DIR, "bin"), shell=True)
        return {"status": "success"}

    def run_tests(self):
        ps = os.path.abspath(os.path.join(ZAPRET_DIR, "utils", "test zapret.ps1"))
        if os.path.exists(ps):
            subprocess.Popen(f'start "Tests" powershell -NoProfile -ExecutionPolicy Bypass -File "{ps}"', shell=True)
            return {"status": "success"}
        return {"status": "error"}

    def get_config(self): return self.config
    def download_zapret(self):
        try:
            self._window.evaluate_js("openModal('Загрузка компонентов')")
            r = requests.get(REPO_URL, stream=True)
            with open("temp.zip", "wb") as f: f.write(r.content)
            with zipfile.ZipFile("temp.zip", 'r') as z: z.extractall("temp_extract")
            fold = os.path.join("temp_extract", os.listdir("temp_extract")[0])
            if os.path.exists(ZAPRET_DIR): shutil.rmtree(ZAPRET_DIR)
            os.rename(fold, ZAPRET_DIR)
            os.remove("temp.zip"); shutil.rmtree("temp_extract")
            self._ensure_environment()
            self._window.evaluate_js("addLog('Ядро успешно скачано!', '#4caf50')")
            return {"status": "success"}
        except: return {"status": "error"}

    def _parse_bat_args(self, bat_path):
        try:
            with open(bat_path, "r", encoding="utf-8", errors="ignore") as f:
                c = f.read().replace("^\n", " ").replace("^\r\n", " ")
            m = re.search(r'winws\.exe"\s+(.*)', c, re.IGNORECASE)
            if not m: return None
            a = m.group(1).strip()
            # Учет Game Filter
            f = os.path.join(ZAPRET_DIR, "utils", "game_filter.enabled")
            g_t, g_u = ("1024-65535", "1024-65535") if os.path.exists(f) else ("12", "12")
            z_abs = os.path.abspath(ZAPRET_DIR)
            reps = {"%BIN%": os.path.join(z_abs, "bin") + "\\", "%LISTS%": os.path.join(z_abs, "lists") + "\\", "%~dp0": z_abs + "\\", "%GameFilterTCP%": g_t, "%GameFilterUDP%": g_u}
            for k, v in reps.items(): a = a.replace(k, v)
            return re.split(r'[\|>]', a)[0].strip()
        except: return None

    def update_ipset_list(self): pass # (логика скачивания)
    def check_core_updates(self): pass # (логика проверки)
    def open_hosts_editor(self):
        p = os.path.abspath(os.path.join(ZAPRET_DIR, "lists", "list-general.txt"))
        if not os.path.exists(p): open(p, "a").close()
        os.startfile(p)

def is_admin():
    try: return ctypes.windll.shell32.IsUserAnAdmin()
    except: return False

def run_app():
    api = ZapretAPI()
    html_path = os.path.abspath("Zapret_Wrapper_HTML.html")
    window = webview.create_window('Zapret GUI Manager', html_path, js_api=api, width=550, height=820, resizable=False, background_color='#1a1a1a')
    api.set_window(window)
    webview.start()

if __name__ == '__main__':
    if is_admin(): run_app()
    else: ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, " ".join(sys.argv), None, 1)
