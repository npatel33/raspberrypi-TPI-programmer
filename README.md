# Raspberry Pi TPI Programmer

A comprehensive TPI (Tiny Programming Interface) programmer for AVR ATtiny microcontrollers, designed for Raspberry Pi with SPI interface.

**Supported devices:** ATtiny4/5/9/10/20/40/102/104

This work is inspired by the Arduino TPI programmer: https://github.com/james-tate/Arduino-TPI-Programmer  
Enhanced with full TPI feature support based on Atmel AVR918 application note.

## Features

### Core Programming Operations
- **Flash Programming**: Program from Intel HEX files with built-in verification
- **Memory Operations**: Comprehensive read, write, erase, and dump capabilities
- **Device Identification**: Automatic device detection and signature verification
- **Section Erase**: Selective erase of program, configuration, or lock bit sections

### Configuration & Security
- **Configuration Bytes**: Read/write device configuration (fuses)
- **Lock Bits**: Security lock bit programming and management
- **Calibration Data**: Read factory oscillator calibration values
- **High Voltage Programming**: Support for HVP mode (when hardware available)

### Interface Modes
- **Command Line Interface**: Direct operations via command line arguments
- **Interactive Mode**: Menu-driven interface for exploratory use
- **Batch Operations**: Support for automated programming workflows

## Prerequisites

### Hardware Requirements
- Raspberry Pi with SPI interface enabled
- TPI target connection (TPICLK, TPIDATA, RESET)
- Optional: High voltage programming circuit for locked devices

### Software Dependencies
```bash
sudo pip3 install wiringpi spidev
```

### Required Libraries
- `wiringpi`: GPIO control and SPI communication
- `spidev`: Low-level SPI interface access

## Hardware Connection

![Hardware Connection Diagram](https://user-images.githubusercontent.com/10621421/166121026-a541ad24-5d97-4a28-ade3-49bc26ccb682.png)

| Raspberry Pi | ATtiny Device | Function |
|--------------|---------------|----------|
| GPIO 18      | Pin 2 (PA0)   | TPIDATA  |
| GPIO 19      | Pin 1 (PA1)   | TPICLK   |
| GPIO 0       | Pin 6 (RESET) | RESET    |
| GND          | Pin 4 (GND)   | Ground   |
| 3.3V         | Pin 5 (VCC)   | Power    |

## Usage

### Command Line Mode

Execute operations directly from the command line:

```bash
# Basic operations
python3 tpi.py --identify              # Identify connected device
python3 tpi.py --dump                  # Dump all memory contents
python3 tpi.py --erase                 # Erase entire chip
python3 tpi.py --program firmware.hex  # Program hex file

# Configuration operations
python3 tpi.py --read-config           # Read configuration byte
python3 tpi.py --write-config 0xFF     # Write configuration byte
python3 tpi.py --set-fuse ckout        # Enable clock output
python3 tpi.py --clear-fuse wdton      # Disable watchdog timer

# Lock bit operations
python3 tpi.py --read-lock             # Read lock bits
python3 tpi.py --write-lock 0xFC       # Program lock bits

# Information gathering
python3 tpi.py --read-cal              # Read calibration byte
python3 tpi.py --device-info           # Show all device information

# Combined operations
python3 tpi.py --erase --program firmware.hex --verify
python3 tpi.py --program firmware.hex --set-fuse ckout --quiet
```

#### Command Line Options

| Option | Description |
|--------|-------------|
| `--identify, -i` | Identify connected device |
| `--program, -p FILE` | Program from Intel hex file |
| `--erase, -e` | Erase entire chip |
| `--dump, -d` | Dump all memory contents |
| `--verify, -v` | Verify programming (with --program) |
| `--read-config` | Read configuration byte |
| `--write-config VALUE` | Write configuration byte |
| `--set-fuse FUSE` | Set configuration bit |
| `--clear-fuse FUSE` | Clear configuration bit |
| `--read-lock` | Read lock bits |
| `--write-lock VALUE` | Write lock bits |
| `--read-cal` | Read calibration byte |
| `--device-info` | Read all device information |
| `--quiet, -q` | Suppress non-essential output |
| `--force, -f` | Skip safety confirmations |

### Interactive Mode

Start interactive mode when no command line arguments are provided:

```bash
python3 tpi.py
```

#### Interactive Commands

| Command | Description |
|---------|-------------|
| **Device Operations** |
| `I` | Identify device (read signature) |
| `D` | Dump all memory contents |
| `R` | Quick reset device |
| **Memory Operations** |
| `P` | Program flash from hex input |
| `E` | Erase entire chip |
| `ES` | Erase specific section |
| **Configuration & Fuses** |
| `FC` | Read configuration byte |
| `WC` | Write configuration byte |
| `SF` | Set configuration bit |
| `CF` | Clear configuration bit |
| **Lock Bits** |
| `RL` | Read lock bits |
| `WL` | Write lock bits |
| `EL` | Erase lock bits |
| **Information** |
| `RC` | Read calibration byte |
| `RS` | Read signature data |
| `RA` | Read all device information |
| **System** |
| `?` | Show help menu |
| `Q` | Quit program |

## Examples

### Basic Programming Workflow

1. **Identify the device:**
   ```bash
   python3 tpi.py --identify
   ```

2. **Program a hex file:**
   ```bash
   python3 tpi.py --program my_firmware.hex
   ```

3. **Verify and configure:**
   ```bash
   python3 tpi.py --dump --read-config
   ```

### Automated Build Integration

```bash
#!/bin/bash
# Build and program script

# Compile firmware (example with avr-gcc)
avr-gcc -mmcu=attiny10 -Os -o firmware.elf firmware.c
avr-objcopy -O ihex firmware.elf firmware.hex

# Program device
python3 tpi.py --erase --program firmware.hex --verify --quiet

if [ $? -eq 0 ]; then
    echo "Programming successful!"
else
    echo "Programming failed!"
    exit 1
fi
```

### Configuration Management

```bash
# Read current configuration
python3 tpi.py --read-config --read-lock --device-info

# Apply new configuration
python3 tpi.py --write-config 0xFF --set-fuse ckout

# Secure the device
python3 tpi.py --write-lock 0xFC --force
```

## Error Handling

The programmer includes comprehensive error handling:

- **Connection verification** before operations
- **Timeout protection** for all NVM operations
- **Signature validation** to ensure correct device
- **Programming verification** with error reporting
- **Graceful cleanup** on interruption or failure

## Troubleshooting

### Common Issues

1. **TPI initialization failed:**
   - Check SPI is enabled: `sudo raspi-config` → Interface Options → SPI → Enable
   - Verify wiring connections
   - Ensure target device has power (3.3V)

2. **Device not detected:**
   - Check RESET pin connection
   - Verify target device is supported
   - Try different SPI speed settings

3. **Programming verification failed:**
   - Check target device power stability
   - Verify hex file integrity
   - Try erasing before programming

### Debug Mode

Enable verbose output for troubleshooting:

```bash
python3 tpi.py --identify --device-info  # No --quiet flag
```

## License

Open source - feel free to modify and distribute.

## Contributing

Contributions welcome! Please ensure:
- Code follows existing style conventions
- New features include documentation
- Test with multiple device types when possible
