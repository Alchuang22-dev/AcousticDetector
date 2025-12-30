#!/usr/bin/env python3
"""
Audio Device Detector for Acoustic Testing on macOS
This script identifies audio devices that might interfere with acoustic experiments.
"""

import subprocess
import json
import re
from typing import List, Dict, Tuple

def get_audio_devices() -> List[Dict]:
    """
    Get all audio devices using system_profiler
    Returns list of device dictionaries with name, manufacturer, and status
    """
    try:
        # Get audio device information from system_profiler
        result = subprocess.run([
            'system_profiler', 'SPAudioDataType', '-json'
        ], capture_output=True, text=True, check=True)
        
        data = json.loads(result.stdout)
        audio_devices = data.get('SPAudioDataType', [{}])[0].get('audio devices', [])
        return audio_devices
    except (subprocess.CalledProcessError, json.JSONDecodeError, IndexError):
        print("Warning: Could not retrieve audio device information via system_profiler")
        return get_audio_devices_fallback()

def get_audio_devices_fallback() -> List[Dict]:
    """
    Fallback method using system_profiler without JSON output
    """
    try:
        result = subprocess.run([
            'system_profiler', 'SPAudioDataType'
        ], capture_output=True, text=True, check=True)
        
        output = result.stdout
        devices = []
        current_device = {}
        
        for line in output.split('\n'):
            line = line.strip()
            if line.startswith('Audio ID:'):
                if current_device:
                    devices.append(current_device)
                current_device = {'_name': '', '_manufacturer': '', '_status': ''}
            elif line.startswith('Name:'):
                current_device['_name'] = line.replace('Name:', '').strip()
            elif line.startswith('Manufacturer:'):
                current_device['_manufacturer'] = line.replace('Manufacturer:', '').strip()
            elif line.startswith('Status:'):
                current_device['_status'] = line.replace('Status:', '').strip()
        
        if current_device and current_device.get('_name'):
            devices.append(current_device)
            
        return devices
    except subprocess.CalledProcessError:
        print("Error: Unable to retrieve audio device information")
        return []

def get_core_audio_devices() -> List[str]:
    """
    Get Core Audio devices using osascript
    """
    try:
        script = '''
        set deviceList to {}
        tell application "System Events"
            set audioDevices to (get every audio device)
            repeat with aDevice in audioDevices
                copy name of aDevice to end of deviceList
            end repeat
        end tell
        return deviceList
        '''
        result = subprocess.run([
            'osascript', '-e', script
        ], capture_output=True, text=True, check=True)
        
        devices = [d.strip() for d in result.stdout.strip().split(',')]
        return [d for d in devices if d]
    except subprocess.CalledProcessError:
        return []

def check_audio_processes() -> List[str]:
    """
    Check for running audio-related processes that might cause interference
    """
    audio_processes = []
    try:
        # Check for common audio applications
        audio_apps = [
            'Audio', ' GarageBand', 'Logic', 'Reaper', 'Ableton',
            'Spotify', 'Music', 'VLC', 'Chrome', 'Firefox'
        ]
        
        result = subprocess.run(['ps', 'aux'], capture_output=True, text=True, check=True)
        for app in audio_apps:
            if app.lower() in result.stdout.lower():
                audio_processes.append(app.strip())
                
    except subprocess.CalledProcessError:
        pass
    
    return list(set(audio_processes))

def identify_interference_devices(devices: List[Dict]) -> List[Tuple[str, str]]:
    """
    Identify devices that might interfere with acoustic testing
    """
    interference_devices = []
    
    # Common keywords for devices that might cause interference
    interference_keywords = [
        'headphone', 'speaker', 'microphone', 'webcam', 'camera',
        'bluetooth', 'airpods', 'earpods', 'displayport', 'hdmi',
        'usb audio', 'built-in', 'aggregate', 'soundflower',
        'blackhole', 'loopback', 'virtual'
    ]
    
    for device in devices:
        name = device.get('_name', '').lower()
        manufacturer = device.get('_manufacturer', '').lower()
        status = device.get('_status', '').lower()
        
        device_info = f"{device.get('_name', '')}"
        if device.get('_manufacturer'):
            device_info += f" ({device.get('_manufacturer', '')})"
            
        # Check for potential interference
        for keyword in interference_keywords:
            if keyword in name or keyword in manufacturer:
                reason = f"Potential interference source: {keyword}"
                if 'in use' in status:
                    reason += " (ACTIVE)"
                interference_devices.append((device_info, reason))
                break
    
    return interference_devices

def main():
    print("🔍 macOS Audio Device Interference Detector")
    print("=" * 50)
    
    # Get audio devices
    print("\n1. Detecting Audio Devices...")
    devices = get_audio_devices()
    
    if not devices:
        print("   No audio devices found via system_profiler")
        # Try Core Audio devices
        core_devices = get_core_audio_devices()
        if core_devices:
            print("   Found Core Audio devices:")
            for device in core_devices:
                print(f"     • {device}")
            devices = [{'_name': d} for d in core_devices]
        else:
            print("   No Core Audio devices found either")
            return
    
    print(f"   Found {len(devices)} audio devices:")
    for i, device in enumerate(devices, 1):
        name = device.get('_name', 'Unknown')
        manufacturer = device.get('_manufacturer', '')
        status = device.get('_status', '')
        
        device_str = f"     {i}. {name}"
        if manufacturer:
            device_str += f" ({manufacturer})"
        if status:
            device_str += f" [{status}]"
        print(device_str)
    
    # Identify interference sources
    print("\n2. Analyzing Potential Interference Sources...")
    interference_devices = identify_interference_devices(devices)
    
    if interference_devices:
        print("   ⚠️  Devices that may interfere with acoustic testing:")
        for device_info, reason in interference_devices:
            print(f"     • {device_info}")
            print(f"       → {reason}")
    else:
        print("   ✅ No obvious interference sources detected")
    
    # Check for interfering applications
    print("\n3. Checking Audio Applications...")
    audio_processes = check_audio_processes()
    
    if audio_processes:
        print("   ⚠️  Active audio applications that may cause interference:")
        for process in audio_processes:
            print(f"     • {process}")
        print("       → Consider closing these applications before testing")
    else:
        print("   ✅ No active audio applications detected")
    
    # Recommendations
    print("\n4. Recommendations:")
    print("   🔧 For clean acoustic testing, consider:")
    
    if interference_devices or audio_processes:
        print("     1. Close all non-essential audio applications")
        print("     2. Disable/unplug unnecessary audio devices")
        print("     3. Use dedicated audio interface for testing")
        print("     4. Check System Preferences > Sound for active devices")
    else:
        print("     1. Your setup appears clean for acoustic testing")
        print("     2. Monitor for new devices during testing")
    
    # Additional system info
    print("\n5. Additional System Information:")
    try:
        # Get default audio device
        result = subprocess.run([
            'defaults', 'read', 'com.apple.coreaudio', 'defaultsystemoutputdevice'
        ], capture_output=True, text=True)
        if result.returncode == 0:
            print("   Default output device ID:", result.stdout.strip())
    except:
        pass
    
    print("\n💡 Tip: Use 'sudo killall coreaudiod' to reset audio services if needed")

if __name__ == "__main__":
    main()