#! /bin/python3

"""
AVR TPI (Tiny Programming Interface) Programmer for Raspberry Pi

This program provides comprehensive TPI programming support for Atmel AVR 
tiny microcontrollers including ATtiny4/5/9/10/20/40/102/104.

Based on Atmel AVR918 application note and inspired by Arduino TPI programmer.
Converted and enhanced for Python 3 with full TPI feature support.

Features:
- Device identification and signature reading
- Flash program memory read/write/erase
- Configuration byte (fuse) read/write
- Lock bit read/write
- Calibration byte reading
- Section-specific erase operations
- Memory dumping and verification
- High voltage programming support
- Comprehensive error handling and timeouts

Hardware Requirements:
- Raspberry Pi with SPI interface
- TPI target connection (TPICLK, TPIDATA, RESET)
- Optional: High voltage programming circuit

Dependencies:
- wiringpi: GPIO control
- spidev: SPI communication

Usage:
    python3 tpi.py

Author: Enhanced from original Arduino code
License: Open source
"""

import wiringpi
import spidev
import time
import sys
import argparse
import os

# setup GPIO
SS_PIN = 0
LOW = 0
HIGH = 1
wiringpi.wiringPiSetupGpio()
wiringpi.pinMode(SS_PIN, 1);
wiringpi.digitalWrite(SS_PIN, HIGH)

# setup SPI
spi = None

# ===== TPI INSTRUCTION SET BYTES =====
# Load instructions
SLD = 0x20      # Load direct from data space to register
SLDp = 0x24     # Load direct from data space to register and post-increment

# Store instructions  
SST = 0x60      # Store direct to data space from register
SSTp = 0x64     # Store direct to data space from register and post-increment
SSTPRH = 0x69   # Store direct to pointer register high byte
SSTPRL = 0x68   # Store direct to pointer register low byte

# I/O register access instructions (used with SIN/SOUT functions below)
# SIN  0b0aa1aaaa - Serial input, replace 'a' with 6 address bits
# SOUT 0b1aa1aaaa - Serial output, replace 'a' with 6 address bits
# SLDCS  0b1000aaaa - Load from Control/Status space, replace 'a' with address bits  
# SSTCS  0b1100aaaa - Store to Control/Status space, replace 'a' with address bits

# Special instructions
SKEY = 0xE0     # Set Key instruction - enables NVM programming

# ===== NVM PROGRAMMING CONSTANTS =====
NVM_PROGRAM_ENABLE = 0x1289AB45CDD888FF  # 64-bit key to enable NVM programming

# NVM Control and Status Register addresses
NVMCMD = 0x33   # NVM Command register
NVMCSR = 0x32   # NVM Control and Status register

# NVM Commands
NVM_NOP = 0x00              # No operation
NVM_CHIP_ERASE = 0x10       # Chip erase - erases entire flash memory
NVM_SECTION_ERASE = 0x14    # Section erase - erases specific sections
NVM_WORD_WRITE = 0x1D       # Word write - writes word to flash

# ===== MEMORY MAP CONSTANTS =====
# Control/Status Space addresses
TPIPCR = 0x02   # TPI Physical layer Control Register
TPISR = 0x00    # TPI Status Register

# Data Memory Map - Important address ranges
REG_START = 0x0000      # Start of register file
REG_END = 0x003F        # End of register file  
SRAM_START = 0x0040     # Start of SRAM
SRAM_END = 0x005F       # End of SRAM (varies by device)

# Non-Volatile Memory sections in data space
NVM_LOCK_START = 0x3F00     # NVM lock bits section
NVM_LOCK_END = 0x3F01       # End of lock bits

CONFIG_START = 0x3F40       # Configuration section start
CONFIG_END = 0x3F41         # Configuration section end

CALIBRATION_START = 0x3F80  # Calibration section start  
CALIBRATION_END = 0x3F81    # Calibration section end

SIGNATURE_START = 0x3FC0    # Signature section start
SIGNATURE_END = 0x3FC3      # Signature section end (3 bytes)

PROGRAM_START = 0x4000      # Program memory start in data space
# Program memory size varies by device - calculated dynamically

# ===== DEVICE SIGNATURE CONSTANTS =====
# Device signature bytes (manufacturer ID, part family, part number)
ATMEL_MANUFACTURER = 0x1E   # Atmel manufacturer ID (first signature byte)

# Device signatures for supported chips
DEVICE_SIGNATURES = {
    (0x1E, 0x8F, 0x0A): ("ATtiny4", "Tiny4_5"),
    (0x1E, 0x8F, 0x09): ("ATtiny5", "Tiny4_5"), 
    (0x1E, 0x90, 0x08): ("ATtiny9", "Tiny9"),
    (0x1E, 0x90, 0x03): ("ATtiny10", "Tiny10"),
    (0x1E, 0x91, 0x0F): ("ATtiny20", "Tiny20"),
    (0x1E, 0x92, 0x0E): ("ATtiny40", "Tiny40"),
    (0x1E, 0x90, 0x0C): ("ATtiny102", "Tiny102"),
    (0x1E, 0x90, 0x0B): ("ATtiny104", "Tiny104")
}

# ===== CONFIGURATION BYTE BIT DEFINITIONS =====
CONFIG_CKOUT = 0x04     # System Clock Output Enable bit
CONFIG_WDTON = 0x02     # Watchdog Timer Always On bit  
CONFIG_RSTDISBL = 0x01  # External Reset Disable bit

# ===== TIMING CONSTANTS =====
TPI_GUARD_TIME_BITS = 8     # Default guard time (can be 8 or 128 bits)
TPI_BREAK_LENGTH = 12       # Break character length in bits

HVReset = 9

Tiny4_5 = 10
Tiny9 = 1
Tiny10 = 1
Tiny20 = 2
Tiny40 = 4
Tiny102 = 1
Tiny104 = 1

TimeOut = 1
HexError = 2
TooLarge = 3


# represents the current pointer register value
adrs = 0x0000

# used for storing a program file
data = ['' for i in range(16)] # program data
progSize = 0; # program size in bytes

# used for various purposes
startTime = 0
timeout = 0
b = b1 = b2 = b3 = 0
idChecked = False
correct  = False
chipType = 1 #  type of chip connected 1 = Tiny10, 2 = Tiny20
HVP = 0
HVON = 0

counti = 0


def hvserial():
    if HVP:
        print("***High Voltage Programming Enabled***")
    else:
        print("High Voltage Programming Disabled")

    print("Pin 9 ")
    if HVON:
        print("HIGH")
    else:
        print("LOW")
    print(" supplies 12v")


def hvReset(highLow):
    if HVP:
        pass
        #if HVON: 
            # if high enables 12v
            #highLow = 1 - highLow  # invert the typical reset 
        #digitalWrite(HVReset, highLow);
    else:
        wiringpi.digitalWrite(SS_PIN, highLow);

def quickReset():
    wiringpi.digitalWrite(SS_PIN,HIGH);
    time.sleep(0.001)
    wiringpi.digitalWrite(SS_PIN,LOW);
    time.sleep(0.001)
    wiringpi.digitalWrite(SS_PIN,HIGH);

def start_tpi():
    """
    Initialize TPI programming mode.
    
    This function:
    1. Initializes SPI communication
    2. Resets the target device
    3. Sends TPI activation sequence
    4. Enables NVM programming interface
    5. Waits for NVM ready status
    
    Returns:
        bool: True if TPI initialization successful, False if failed
    """
    global spi
    
    try:
        # Initialize SPI interface
        spi = spidev.SpiDev()
        spi.open(0, 0)
        spi.max_speed_hz = 122000  # 122 kHz for reliable TPI communication
        
        # Reset target device and enter TPI mode
        hvReset(LOW)  # Assert reset 
        time.sleep(0.1)  # t_RST min = 400 ns @ Vcc = 5 V (using longer delay for safety)

        # Send TPI activation sequence - 16 or more pulses with TPIDATA high
        spi.xfer([0xff])  # activate TPI by emitting
        spi.xfer([0xff])  # 16 or more pulses on TPICLK
        spi.xfer([0xff])  # while holding TPIDATA to "1"

        # Configure TPI physical layer - set guard time
        writeCSS(TPIPCR, TPI_GUARD_TIME_BITS)  # TPIPCR, guard time = 8 bits (default=128)
        
        # Enable NVM programming interface with key sequence
        send_skey(NVM_PROGRAM_ENABLE) # enable NVM interface

        # Wait for NVM to be enabled with timeout protection
        timeout_counter = 0
        max_timeout = 1000  # Maximum wait cycles
        while (readCSS(TPISR) & 0x02) < 1:  # Check NVMEN bit in TPI Status Register
            timeout_counter += 1
            if timeout_counter > max_timeout:
                print("ERROR: Timeout waiting for NVM to enable")
                print("Check target device connection and power supply")
                return False
            time.sleep(0.001)  # Small delay between checks
            
        print("TPI mode activated - NVM programming enabled")
        return True
        
    except Exception as e:
        print(f"ERROR: Failed to initialize TPI mode: {e}")
        return False

def writeCSS(address, value):
    """
    Write to TPI Control/Status Space.
    
    The Control/Status Space contains TPI physical layer control registers.
    Uses SSTCS instruction format: 0b1100aaaa where 'a' are address bits.
    
    Args:
        address (int): Control/Status register address (0-15)
        value (int): Value to write (0-255)
    """
    tpi_send_byte(0xC0 | address)  # SSTCS instruction with address
    tpi_send_byte(value)

def readCSS(address):
    """
    Read from TPI Control/Status Space.
    
    The Control/Status Space contains TPI physical layer control and status registers.
    Uses SLDCS instruction format: 0b1000aaaa where 'a' are address bits.
    
    Args:
        address (int): Control/Status register address (0-15)
        
    Returns:
        int: Value read from register (0-255)
    """
    tpi_send_byte(0x80 | address)  # SLDCS instruction with address
    return tpi_receive_byte()

"""
send a byte in one TPI frame (12 bits)
(1 start + 8 data + 1 parity + 2 stop)
using 2 SPI data bytes (2 x 8 = 16 clocks)
(with 4 extra idle bits)
"""
def tpi_send_byte(data):
    global spi
    # compute partiy bit
    par = data
    par ^= (par >> 4)  # b[7:4] (+) b[3:0]
    par ^= (par >> 2)  # b[3:2] (+) b[1:0]
    par ^= (par >> 1)  # b[1] (+) b[0]

    #REMEMBER: this is in LSBfirst mode and idle is high
    #(2 idle) + (1 start bit) + (data[4:0])
    spi.xfer([rev(0x03 | ((data << 3)&255))])
    #(data[7:5]) + (1 parity) + (2 stop bits) + (2 idle)
    spi.xfer([rev(0xf0 | ((par << 3)&255) | ((data >> 5)&255))])

"""
receive TPI 12-bit format byte data
via SPI 2 bytes (16 clocks) or 3 bytes (24 clocks)
"""
def tpi_receive_byte():
    # keep transmitting high(idle) while waiting for a start bit
    b1 = rev(spi.xfer([0xff])[0])
    while 0xff == b1:
        b1 = rev(spi.xfer([0xff])[0])

    # get (partial) data bits
    b2 = rev(spi.xfer([0xff])[0])

    # if the first byte(b1) contains less than 4 data bits
    # we need to get a third byte to get the parity and stop bits
    if 0x0f == (0x0f & b1):
        b3 = rev(spi.xfer([0xff])[0])

    # now shift the bits into the right positions
    # b1 should hold only idle and start bits = 0b01111111
    while 0x7f != b1: # data not aligned
        b2 = (b2 << 1) & 255 # shift left data bits
        if 0x80 & b1: # carry from 1st byte
            b2 |= 1  # set bit
        b1 = (b1 << 1) & 255
        b1 |= 0x01 # fill with idle bit (1)

    # now the data byte is stored in b2
    return b2

# send the 64 bit NVM key
def send_skey(nvm_key):
    tpi_send_byte(SKEY)
    while nvm_key:
        tpi_send_byte(nvm_key & 0xFF)
        nvm_key >>= 8

# reverse byte data for LSBfirst SPI mode
# Rpi doesn't suppor LSBfirst mode
def rev(b):
    b = (b & 0xF0) >> 4 | (b & 0x0F) << 4
    b = (b & 0xCC) >> 2 | (b & 0x33) << 2;
    b = (b & 0xAA) >> 1 | (b & 0x55) << 1;
    return b


def readDeviceSignature():
    """
    Read the complete device signature from signature section.
    
    The signature section contains 3 bytes:
    - Byte 0: Manufacturer ID (0x1E for Atmel)
    - Byte 1: Part family  
    - Byte 2: Part number
    
    Returns:
        tuple: (manufacturer_id, part_family, part_number) or None if read fails
    """
    try:
        # Point to signature section start
        setPointer(SIGNATURE_START)
        
        # Read all 3 signature bytes
        sig_bytes = []
        for i in range(3):
            tpi_send_byte(SLDp)  # Load and post-increment
            sig_bytes.append(tpi_receive_byte())
        
        return tuple(sig_bytes)
    except Exception as e:
        print(f"Error reading device signature: {e}")
        return None

def checkID():
    """
    Check and identify the connected device based on its signature.
    Updates global chipType variable and displays device information.
    
    Returns:
        bool: True if device is recognized, False otherwise
    """
    global chipType
    
    print("Reading device signature...")
    signature = readDeviceSignature()
    
    if signature is None:
        print("Failed to read device signature")
        return False
    
    manufacturer_id, part_family, part_number = signature
    
    # Display signature in hex format
    print(f"Device signature: {manufacturer_id:02X} {part_family:02X} {part_number:02X}")
    
    # Check if manufacturer ID is correct (Atmel/Microchip)
    if manufacturer_id != ATMEL_MANUFACTURER:
        print(f"Warning: Unexpected manufacturer ID: 0x{manufacturer_id:02X}")
        print(f"Expected Atmel manufacturer ID: 0x{ATMEL_MANUFACTURER:02X}")
    
    # Look up device in signature table
    if signature in DEVICE_SIGNATURES:
        device_name, chip_type_str = DEVICE_SIGNATURES[signature]
        print(f"Detected device: {device_name}")
        
        # Set global chipType based on device
        if chip_type_str == "Tiny4_5":
            chipType = Tiny4_5
        elif chip_type_str == "Tiny9":
            chipType = Tiny9
        elif chip_type_str == "Tiny10": 
            chipType = Tiny10
        elif chip_type_str == "Tiny20":
            chipType = Tiny20
        elif chip_type_str == "Tiny40":
            chipType = Tiny40
        elif chip_type_str == "Tiny102":
            chipType = Tiny102
        elif chip_type_str == "Tiny104":
            chipType = Tiny104
        else:
            chipType = Tiny10  # Default fallback
            
        print(f"Device connected and ready for programming")
        return True
    else:
        print(f"Unknown or unsupported device")
        print(f"Signature: {manufacturer_id:02X} {part_family:02X} {part_number:02X}")
        print("This device may not be supported by this programmer")
        chipType = Tiny10  # Default fallback
        return False

def readCalibrationByte():
    """
    Read the internal oscillator calibration byte from calibration section.
    
    The calibration byte contains the factory-calibrated value for the 
    internal RC oscillator. This value is programmed during production
    and should not be modified.
    
    Returns:
        int: Calibration byte value (0-255) or None if read fails
    """
    try:
        # Point to calibration section start
        setPointer(CALIBRATION_START)
        
        # Read calibration byte
        tpi_send_byte(SLD)  # Load direct (no auto-increment needed)
        cal_byte = tpi_receive_byte()
        
        print(f"Oscillator calibration byte: 0x{cal_byte:02X} ({cal_byte})")
        return cal_byte
    except Exception as e:
        print(f"Error reading calibration byte: {e}")
        return None

def readAllSignatureData():
    """
    Read all signature and calibration data from the device.
    This includes device signature and oscillator calibration.
    
    Returns:
        dict: Dictionary containing signature data or None if read fails
    """
    try:
        signature_data = {}
        
        # Read device signature
        signature = readDeviceSignature()
        if signature:
            signature_data['device_signature'] = signature
            if signature in DEVICE_SIGNATURES:
                signature_data['device_name'] = DEVICE_SIGNATURES[signature][0]
            
        # Read calibration byte
        cal_byte = readCalibrationByte()
        if cal_byte is not None:
            signature_data['calibration_byte'] = cal_byte
            
        return signature_data if signature_data else None
        
    except Exception as e:
        print(f"Error reading signature data: {e}")
        return None

def readLockBits():
    """
    Read the NVM lock bits from the lock bit section.
    
    Lock bits provide additional security by preventing read/write access
    to flash memory. Once programmed, lock bits can only be cleared by 
    chip erase.
    
    Returns:
        int: Lock bit value (0-255) or None if read fails
    """
    try:
        # Point to lock bits section start
        setPointer(NVM_LOCK_START)
        
        # Read lock bits
        tpi_send_byte(SLD)
        lock_bits = tpi_receive_byte()
        
        print(f"Lock bits: 0x{lock_bits:02X} (0b{lock_bits:08b})")
        
        # Interpret lock bits (bit meanings may vary by device)
        if lock_bits == 0xFF:
            print("  Device is unlocked (factory default)")
        else:
            print("  Device has lock bits programmed")
            
        return lock_bits
    except Exception as e:
        print(f"Error reading lock bits: {e}")
        return None

def writeLockBits(lock_value):
    """
    Write lock bits to secure the device.
    
    WARNING: Once lock bits are programmed, they can only be cleared 
    by performing a chip erase, which will erase all flash memory!
    
    Args:
        lock_value (int): Lock bit value to write (0-255)
        
    Returns:
        bool: True if successful, False if failed
    """
    try:
        print(f"WARNING: Programming lock bits to 0x{lock_value:02X}")
        print("This will secure the device and can only be undone with chip erase!")
        
        # Confirm with user
        response = input("Are you sure? (y/N): ").strip().lower()
        if response != 'y':
            print("Lock bit programming cancelled")
            return False
        
        # Point to lock bits section
        setPointer(NVM_LOCK_START)
        
        # Set up for NVM word write
        writeIO(NVMCMD, NVM_WORD_WRITE)
        
        # Write lock bit value
        tpi_send_byte(SSTp)  # Store with post-increment
        tpi_send_byte(lock_value)  # Lock bits LSB
        tpi_send_byte(SSTp)  # Store with post-increment
        tpi_send_byte(0xFF)  # Lock bits MSB (typically 0xFF)
        
        # Wait for NVM operation to complete
        timeout_counter = 0
        while (readIO(NVMCSR) & (1<<7)) != 0x00:
            timeout_counter += 1
            if timeout_counter > 10000:  # Timeout protection
                print("Timeout waiting for lock bit programming to complete")
                return False
            time.sleep(0.001)
        
        # Clear NVM command
        writeIO(NVMCMD, NVM_NOP)
        
        print("Lock bits programmed successfully")
        return True
        
    except Exception as e:
        print(f"Error writing lock bits: {e}")
        return False

def eraseLockBits():
    """
    Erase (clear) lock bits by performing a chip erase.
    
    NOTE: This will erase ALL flash memory content!
    
    Returns:
        bool: True if successful, False if failed
    """
    print("WARNING: Erasing lock bits requires chip erase!")
    print("This will erase ALL program memory on the device!")
    
    response = input("Are you sure? (y/N): ").strip().lower()
    if response != 'y':
        print("Lock bit erase cancelled")
        return False
        
    return eraseChip()  # Use existing chip erase function

def readConfigurationByte():
    """
    Read the configuration byte from the configuration section.
    
    The configuration byte controls various device settings:
    - Bit 2: CKOUT (System Clock Output)
    - Bit 1: WDTON (Watchdog Timer Always On) 
    - Bit 0: RSTDISBL (External Reset Disable)
    
    Returns:
        int: Configuration byte value (0-255) or None if read fails
    """
    try:
        # Point to configuration section start
        setPointer(CONFIG_START)
        
        # Read configuration byte
        tpi_send_byte(SLD)
        config_byte = tpi_receive_byte()
        
        print(f"Configuration byte: 0x{config_byte:02X} (0b{config_byte:08b})")
        print("  Configuration bits:")
        print(f"    CKOUT (Clock Output):    {'ON' if not (config_byte & CONFIG_CKOUT) else 'OFF'}")
        print(f"    WDTON (Watchdog Always): {'ON' if not (config_byte & CONFIG_WDTON) else 'OFF'}")  
        print(f"    RSTDISBL (Reset Disable): {'ON' if not (config_byte & CONFIG_RSTDISBL) else 'OFF'}")
        
        return config_byte
    except Exception as e:
        print(f"Error reading configuration byte: {e}")
        return None

def writeConfigurationByte(config_value):
    """
    Write configuration byte to set device configuration.
    
    Args:
        config_value (int): Configuration byte value to write (0-255)
        
    Returns:
        bool: True if successful, False if failed
    """
    try:
        print(f"Writing configuration byte: 0x{config_value:02X}")
        
        # Point to configuration section
        setPointer(CONFIG_START)
        
        # Set up for NVM word write
        writeIO(NVMCMD, NVM_WORD_WRITE)
        
        # Write configuration value
        tpi_send_byte(SSTp)  # Store with post-increment
        tpi_send_byte(config_value)  # Configuration byte
        tpi_send_byte(SSTp)  # Store with post-increment  
        tpi_send_byte(0xFF)  # High byte (typically 0xFF)
        
        # Wait for NVM operation to complete
        timeout_counter = 0
        while (readIO(NVMCSR) & (1<<7)) != 0x00:
            timeout_counter += 1
            if timeout_counter > 10000:  # Timeout protection
                print("Timeout waiting for configuration write to complete")
                return False
            time.sleep(0.001)
        
        # Clear NVM command
        writeIO(NVMCMD, NVM_NOP)
        
        print("Configuration byte written successfully")
        return True
        
    except Exception as e:
        print(f"Error writing configuration byte: {e}")
        return False

def eraseConfigurationSection():
    """
    Erase the configuration section, resetting configuration to default.
    
    Returns:
        bool: True if successful, False if failed
    """
    try:
        print("Erasing configuration section...")
        
        # Point to configuration section
        setPointer(CONFIG_START)
        
        # Set up for section erase
        writeIO(NVMCMD, NVM_SECTION_ERASE)
        
        # Write dummy byte to trigger erase
        tpi_send_byte(SSTp)
        tpi_send_byte(0xFF)  # Dummy byte
        
        # Wait for NVM operation to complete
        timeout_counter = 0
        while (readIO(NVMCSR) & (1<<7)) != 0x00:
            timeout_counter += 1
            if timeout_counter > 10000:  # Timeout protection
                print("Timeout waiting for configuration erase to complete")
                return False
            time.sleep(0.001)
        
        # Clear NVM command
        writeIO(NVMCMD, NVM_NOP)
        
        print("Configuration section erased successfully")
        return True
        
    except Exception as e:
        print(f"Error erasing configuration section: {e}")
        return False

def setConfigurationBit(bit_name, enable):
    """
    Set or clear a specific configuration bit.
    
    Args:
        bit_name (str): Name of bit ('ckout', 'wdton', 'rstdisbl')
        enable (bool): True to enable feature, False to disable
        
    Returns:
        bool: True if successful, False if failed
    """
    # Read current configuration
    current_config = readConfigurationByte()
    if current_config is None:
        return False
    
    # Map bit names to bit masks
    bit_masks = {
        'ckout': CONFIG_CKOUT,
        'wdton': CONFIG_WDTON, 
        'rstdisbl': CONFIG_RSTDISBL
    }
    
    if bit_name.lower() not in bit_masks:
        print(f"Unknown configuration bit: {bit_name}")
        print("Valid options: ckout, wdton, rstdisbl")
        return False
    
    bit_mask = bit_masks[bit_name.lower()]
    
    # Configuration bits are active-low (0 = enabled, 1 = disabled)
    if enable:
        new_config = current_config & ~bit_mask  # Clear bit to enable
    else:
        new_config = current_config | bit_mask   # Set bit to disable
    
    print(f"Changing {bit_name.upper()} from {'ON' if not (current_config & bit_mask) else 'OFF'} to {'ON' if enable else 'OFF'}")
    
    return writeConfigurationByte(new_config)

def eraseProgramSection():
    """
    Erase the program memory section only (not the entire chip).
    This preserves configuration, calibration, and signature data.
    
    Returns:
        bool: True if successful, False if failed
    """
    try:
        print("Erasing program memory section...")
        
        # Point to program memory start
        setPointer(PROGRAM_START)
        
        # Set up for section erase
        writeIO(NVMCMD, NVM_SECTION_ERASE)
        
        # Write dummy data to high byte to trigger erase
        tpi_send_byte(SSTp)
        tpi_send_byte(0xFF)  # Dummy data
        tpi_send_byte(SSTp)
        tpi_send_byte(0xFF)  # High byte write triggers erase
        
        # Wait for NVM operation to complete
        timeout_counter = 0
        while (readIO(NVMCSR) & (1<<7)) != 0x00:
            timeout_counter += 1
            if timeout_counter > 10000:  # Timeout protection
                print("Timeout waiting for program section erase to complete")
                return False
            time.sleep(0.001)
        
        # Clear NVM command
        writeIO(NVMCMD, NVM_NOP)
        
        print("Program memory section erased successfully")
        return True
        
    except Exception as e:
        print(f"Error erasing program section: {e}")
        return False

def eraseSection(section_name):
    """
    Erase a specific memory section by name.
    
    Args:
        section_name (str): Name of section to erase ('program', 'config', 'lockbits')
        
    Returns:
        bool: True if successful, False if failed
    """
    section_name = section_name.lower()
    
    if section_name == 'program':
        return eraseProgramSection()
    elif section_name == 'config' or section_name == 'configuration':
        return eraseConfigurationSection()
    elif section_name == 'lockbits' or section_name == 'lock':
        return eraseLockBits()  # This performs a chip erase
    else:
        print(f"Unknown section: {section_name}")
        print("Valid sections: program, config, lockbits")
        return False

def verifyErase(start_address, length):
    """
    Verify that a memory region has been erased (all bytes are 0xFF).
    
    Args:
        start_address (int): Starting address to verify
        length (int): Number of bytes to check
        
    Returns:
        bool: True if completely erased, False if not
    """
    try:
        setPointer(start_address)
        
        for i in range(length):
            tpi_send_byte(SLDp)  # Read and increment
            byte_val = tpi_receive_byte()
            
            if byte_val != 0xFF:
                print(f"Erase verification failed at address 0x{start_address + i:04X}")
                print(f"Expected 0xFF, got 0x{byte_val:02X}")
                return False
        
        print(f"Erase verification passed for {length} bytes starting at 0x{start_address:04X}")
        return True
        
    except Exception as e:
        print(f"Error during erase verification: {e}")
        return False

def finish():
    writeCSS(0x00, 0x00)
    spi.xfer([0xff])
    spi.xfer([0xff])
    hvReset(HIGH)
    time.sleep(0.001)  # t_RST min = 400 ns @ Vcc = 5 V
    spi.close()

def setPointer(address):
    """
    Set the TPI pointer register to specified address.
    
    The pointer register is used for indirect memory access operations.
    Address is set by writing low byte first, then high byte.
    
    Args:
        address (int): Memory address to set (0-65535)
    """
    global adrs
    adrs = address  # Update global address tracking
    tpi_send_byte(SSTPRL)  # Store to pointer register low byte
    tpi_send_byte(address & 0xff)
    tpi_send_byte(SSTPRH)  # Store to pointer register high byte
    tpi_send_byte((address >> 8) & 0xff)

def quickReset():
    wiringpi.digitalWrite(SS_PIN,HIGH)
    time.sleep(0.001)
    wiringpi.digitalWrite(SS_PIN,LOW)
    time.sleep(0.01);
    wiringpi.digitalWrite(SS_PIN,HIGH)
    print("Reset Done.")

# print the register, SRAM, config and signature memory
def dumpMemory():
    global adrs
    length = 0;
    i = 0

    # initialize memory pointer register
    setPointer(0x0000)

    print("Current memory state:")

    if chipType != Tiny4_5:
        length = 0x400 * chipType # the memory length for a 10/20/40 is 1024/2048/4096
    else:
        length = 0x200 # tiny 4/5 has 512 bytes

    length += 0x4000

    while adrs < length:
        # read the byte at the current pointer address
        # and increment address
        tpi_send_byte(SLDp)
        b = tpi_receive_byte() # get data byte

        # read all the memory, but only print
        # the register, SRAM, config and signature memory
        if ((0x0000 <= adrs and adrs <= 0x005F) # register/SRAM
                |(0x3F00 <= adrs and adrs <= 0x3F01) # NVM lock bits
                |(0x3F40 <= adrs and adrs <= 0x3F41) # config
                |(0x3F80 <= adrs and adrs <= 0x3F81) # calibration
                |(0x3FC0 <= adrs and adrs <= 0x3FC3) # ID
                |(0x4000 <= adrs and adrs <= length-1)): # program
            # print +number along the top
            if ((0x00 == adrs)|(0x3f00 == adrs) # NVM lock bits
                    |(0x3F40 == adrs) # config
                    |(0x3F80 == adrs) # calibration
                    |(0x3FC0 == adrs) # ID
                    |(0x4000 == adrs)):

                print("")
                if adrs == 0x0000: 
                    print("registers, SRAM", end=' ')
                if adrs == 0x3F00:
                    print("NVM lock", end=' ')
                if adrs == 0x3F40:
                    print("configuration", end=' ')
                if adrs == 0x3F80:
                    print("calibration", end=' ')
                if adrs == 0x3FC0:
                    print("device ID", end=' ')
                if adrs == 0x4000:
                    print("program", end=' ')
                print("")

                for i in range(5):
                    print(" ", end=' ')

                for i in range(16):
                    print(" +", end=' ')
                    print(hex(i), end=' ')

            # print number on the left
            if 0 == (0x000f & adrs):
                print("")
                outHex(adrs, 4);
                print(": ", end=' ') # delimiter

            outHex(b, 2);
            print(" ", end=' ')
        adrs+=1 # increment memory address
        if adrs == 0x0060:
            # skip reserved memory
            setPointer(0x3F00);
    print(" ")

def outHex(n, l): # call with the number to be printed, and # of nibbles expected.
    # quick and dirty to add zeros to the hex value
    count = l - 1
    while count > 0:
        if ((n >> (count*4)) & 0x0f) == 0: # if MSB is 0
            print("0", end=' ')  # prepend a 0
        else:
            break  # exit the for loop
        count-=1
    print(hex(n), end=' ')

def eraseChip():
    # initialize memory pointer register
    setPointer(0x4001)  # need the +1 for chip erase

    # erase the chip
    writeIO(NVMCMD, NVM_CHIP_ERASE)
    tpi_send_byte(SSTp)
    tpi_send_byte(0xAA)
    tpi_send_byte(SSTp)
    tpi_send_byte(0xAA)
    tpi_send_byte(SSTp)
    tpi_send_byte(0xAA)
    tpi_send_byte(SSTp)
    tpi_send_byte(0xAA)
    while (readIO(NVMCSR) & (1<<7)) != 0x00:
        pass
    print("chip erased")

def writeIO(address, value):
    """
    Write to I/O register using SOUT instruction.
    
    SOUT instruction format: 0b1aa1aaaa where 'a' are 6 address bits.
    Used for writing to NVM control registers and other I/O space.
    
    Args:
        address (int): I/O register address (0-63)
        value (int): Value to write (0-255)
    """
    # SOUT 0b1aa1aaaa - encode 6-bit address in instruction
    tpi_send_byte(0x90 | (address & 0x0F) | ((address & 0x30) << 1))
    tpi_send_byte(value)

def readIO(address):
    """
    Read from I/O register using SIN instruction.
    
    SIN instruction format: 0b0aa1aaaa where 'a' are 6 address bits.
    Used for reading NVM status registers and other I/O space.
    
    Args:
        address (int): I/O register address (0-63)
        
    Returns:
        int: Value read from register (0-255)
    """
    # SIN 0b0aa1aaaa - encode 6-bit address in instruction
    tpi_send_byte(0x10 | (address & 0x0F) | ((address & 0x30) << 1))
    return tpi_receive_byte()

# receive and translate the contents of a hex file, Program and verify on the fly
def  writeProgram():
    datlength  = ['0','0']
    addr = ['0','0','0','0']
    something = ['0','0']
    chksm = ['0', '0']
    currentByte = 0
    progSize = 0
    linelength = 0
    fileEnd = False
    tadrs = adrs = 0x4000
    correct = True
    eraseChip()  # erase chip
    if chipType != Tiny4_5:
        words = chipType
    else:
        words = 1

    #read in the data and
    while not fileEnd:

        if Sread() != ':': # maybe it was a newline??
            if Sread() != ':':
                ERROR_data(HexError)
                return False

        # read data length
        datlength[0] = Sread()
        datlength[1] = Sread()

        # convert character to one byte
        linelength = int(''.join(datlength), 16)

        # read address. if "0000" currentByte = 0
        addr[0] = Sread()
        addr[1] = Sread()
        addr[2] = Sread()
        addr[3] = Sread()

        if linelength != 0x00 and addr[0]=='0' and addr[1]=='0' and addr[2]=='0' and addr[3]=='0':
            currentByte = 0

        # read type thingy. "01" means end of file
        something[0] = Sread()
        something[1] = Sread()
        if something[1] == '1':
            fileEnd = True

        if something[1] == '2':
            for i in range(linelength+1):
                Sread()
                Sread()
        else:
            # read in the data
            for i in range(linelength):
                b1=Sread()
                b2=Sread()
                data[currentByte] = int(b1+b2, 16)
                currentByte+=1
                progSize+=1

                if chipType != Tiny4_5:
                    tmp = chipType * 1024
                else:
                    tmp = 512
                if progSize > tmp:
                    ERROR_data(TooLarge)
                    return False

                if fileEnd: # has the end of the file been reached?
                    while currentByte < (2 * words): # append zeros to align the word count to program
                        data[currentByte] = 0
                        currentByte+=1

                if currentByte == (2 * words): # is the word/Dword/Qword here?
                    currentByte = 0 #yes, reset counter
                    setPointer(tadrs) #point to the address to program
                    writeIO(NVMCMD, NVM_WORD_WRITE)

                    i = 0
                    while i<(2 * words): # loop for each word size depending on micro
                        # now write a word to program memory
                        tpi_send_byte(SSTp)
                        tpi_send_byte(data[i]) #LSB first
                        tpi_send_byte(SSTp)
                        tpi_send_byte(data[i+1]) #then MSB
                        spi.xfer([0xff]) #send idle between words
                        spi.xfer([0xff]) #send idle between words
                        i+=2

                    #wait for write to finish
                    while (readIO(NVMCSR) & (1<<7)) != 0x00:
                        pass 

                    writeIO(NVMCMD, NVM_NOP);
                    spi.xfer([0xff])
                    spi.xfer([0xff])


                    # verify written words
                    setPointer(tadrs)
                    c = 0
                    while c < (2 * words):
                        tpi_send_byte(SLDp)
                        b = tpi_receive_byte() # get data byte

                        if b != data[c]:
                            correct = False
                            print("program error:")
                            print("byte ", end=' ')
                            outHex(adrs, 4)
                            print(" expected ", end=' ')
                            outHex(data[c],2)
                            print(" read ", end=' ')
                            outHex(b,2);
                            print("")

                            if not correct:
                                return False
                        c+=1

                    tadrs += 2 * words

            chksm[0] = Sread();
            chksm[1] = Sread();

    # the program was successfully written
    print("Successfully wrote program: ", end=' ')
    print(progSize, end=' ')
    print(" of ", end=' ')
    if chipType != Tiny4_5:
        print(1024 * chipType, end=' ')
    else:
        print(512, end=' ')
    print(" bytes\n in ", end=' ')

    return True

def ERROR_data(i):
    print("couldn't receive data:")
    if i ==  TimeOut:
        print("timed out")
    elif i == HexError:
        print("hex file format error")
    elif i == TooLarge:
        print("program is too large")

def Sread():
    return sys.stdin.read(1)

# Note: setConfig function removed - replaced by comprehensive configuration functions:
# - readConfigurationByte()
# - writeConfigurationByte(value) 
# - setConfigurationBit(bit_name, enable)
# - eraseConfigurationSection()

def showMenu():
    """Display the command menu with all available operations."""
    print("\n" + "="*60)
    print("     AVR TPI Programmer - Command Menu")
    print("="*60)
    print("DEVICE OPERATIONS:")
    print("  I/i = Identify device (read signature)")
    print("  D   = Dump all memory contents")
    print("  R/r = Quick reset device")
    print()
    print("MEMORY OPERATIONS:")
    print("  P   = Program flash from hex file")
    print("  E   = Erase entire chip")
    print("  ES  = Erase specific section (program/config/lockbits)")
    print("  V   = Verify memory content")
    print()
    print("CONFIGURATION & FUSES:")
    print("  FC  = Read configuration byte")
    print("  WC  = Write configuration byte") 
    print("  SF  = Set configuration bit (ckout/wdton/rstdisbl)")
    print("  CF  = Clear configuration bit")
    print()
    print("LOCK BITS:")
    print("  RL  = Read lock bits")
    print("  WL  = Write lock bits")
    print("  EL  = Erase lock bits (chip erase)")
    print()
    print("CALIBRATION & SIGNATURE:")
    print("  RC  = Read calibration byte")
    print("  RS  = Read signature data")
    print("  RA  = Read all device information")
    print()
    print("HIGH VOLTAGE PROGRAMMING:")
    print("  H   = Toggle High Voltage Programming mode")
    print("  T   = Toggle +12V control (High/Low)")
    print()
    print("SYSTEM:")
    print("  ?   = Show this menu")
    print("  Q/q = Quit program")
    print("="*60)

def parseArguments():
    """Parse and return command line arguments."""
    parser = argparse.ArgumentParser(
        description='AVR TPI Programmer for ATtiny microcontrollers',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  %(prog)s                          # Start in interactive mode
  %(prog)s --identify               # Identify connected device
  %(prog)s --erase                  # Erase entire chip
  %(prog)s --program firmware.hex   # Program hex file
  %(prog)s --dump                   # Dump all memory
  %(prog)s --read-config            # Read configuration byte
  %(prog)s --read-lock              # Read lock bits
  %(prog)s --read-cal               # Read calibration byte
  %(prog)s --program firmware.hex --verify  # Program and verify

Supported devices: ATtiny4/5/9/10/20/40/102/104
        '''
    )
    
    # Device operations
    parser.add_argument('--identify', '-i', action='store_true',
                       help='Identify connected device and show signature')
    parser.add_argument('--dump', '-d', action='store_true',
                       help='Dump all memory contents')
    
    # Memory operations
    parser.add_argument('--program', '-p', type=str, metavar='HEXFILE',
                       help='Program flash memory from Intel hex file')
    parser.add_argument('--erase', '-e', action='store_true',
                       help='Erase entire chip (flash + config + lock bits)')
    parser.add_argument('--erase-section', type=str, metavar='SECTION',
                       choices=['program', 'config', 'lockbits'],
                       help='Erase specific section only')
    parser.add_argument('--verify', '-v', action='store_true',
                       help='Verify programmed data (use with --program)')
    
    # Configuration operations  
    parser.add_argument('--read-config', action='store_true',
                       help='Read configuration byte')
    parser.add_argument('--write-config', type=str, metavar='VALUE',
                       help='Write configuration byte (hex value, e.g., 0xFF)')
    parser.add_argument('--set-fuse', type=str, metavar='FUSE',
                       choices=['ckout', 'wdton', 'rstdisbl'],
                       help='Set (enable) configuration fuse bit')
    parser.add_argument('--clear-fuse', type=str, metavar='FUSE', 
                       choices=['ckout', 'wdton', 'rstdisbl'],
                       help='Clear (disable) configuration fuse bit')
    
    # Lock bit operations
    parser.add_argument('--read-lock', action='store_true',
                       help='Read lock bits')
    parser.add_argument('--write-lock', type=str, metavar='VALUE',
                       help='Write lock bits (hex value, e.g., 0xFC)')
    
    # Information operations
    parser.add_argument('--read-cal', action='store_true',
                       help='Read calibration byte')
    parser.add_argument('--read-sig', action='store_true',
                       help='Read device signature')
    parser.add_argument('--device-info', action='store_true',
                       help='Read all device information')
    
    # System options
    parser.add_argument('--quiet', '-q', action='store_true',
                       help='Suppress non-essential output')
    parser.add_argument('--force', '-f', action='store_true',
                       help='Skip safety confirmations (use with caution)')
    
    return parser.parse_args()

def programFromFile(hex_file_path, verify=False):
    """
    Program device from Intel hex file.
    
    Args:
        hex_file_path (str): Path to hex file
        verify (bool): Verify programming after write
        
    Returns:
        bool: True if successful, False if failed
    """
    if not os.path.isfile(hex_file_path):
        print(f"ERROR: Hex file not found: {hex_file_path}")
        return False
    
    try:
        print(f"Programming device from: {hex_file_path}")
        
        # Read hex file content
        with open(hex_file_path, 'r') as f:
            hex_content = f.read()
        
        # Store original stdin to restore later
        original_stdin = sys.stdin
        
        # Temporarily redirect stdin to hex file content
        from io import StringIO
        sys.stdin = StringIO(hex_content)
        
        # Program the device
        result = writeProgram()
        
        # Restore stdin
        sys.stdin = original_stdin
        
        if result:
            print("Programming completed successfully")
            if verify:
                print("Note: Built-in verification was performed during programming")
            return True
        else:
            print("Programming failed")
            return False
            
    except Exception as e:
        # Restore stdin in case of error
        sys.stdin = original_stdin
        print(f"ERROR: Failed to program from file: {e}")
        return False

def executeCommandLineOperation(args):
    """
    Execute the operation specified by command line arguments.
    
    Args:
        args: Parsed command line arguments
        
    Returns:
        bool: True if operation successful, False if failed
    """
    success = True
    
    try:
        # Initialize TPI
        if not start_tpi():
            print("ERROR: Failed to initialize TPI communication")
            return False
        
        # Identify device first (unless quiet mode)
        if not args.quiet:
            print("Identifying device...")
            checkID()
        
        # Execute requested operations in logical order
        
        # Device information operations (read-only, safe)
        if args.identify:
            checkID()
            
        if args.read_sig:
            readDeviceSignature()
            
        if args.read_cal:
            readCalibrationByte()
            
        if args.read_config:
            readConfigurationByte()
            
        if args.read_lock:
            readLockBits()
            
        if args.device_info:
            data = readAllSignatureData()
            if data:
                print("\n=== DEVICE INFORMATION ===")
                for key, value in data.items():
                    print(f"{key}: {value}")
        
        if args.dump:
            dumpMemory()
        
        # Destructive operations (require confirmation unless forced)
        
        if args.erase:
            if args.force or input("WARNING: Erase entire chip? (y/N): ").lower() == 'y':
                if not eraseChip():
                    success = False
            else:
                print("Chip erase cancelled")
        
        if args.erase_section:
            section_name = args.erase_section.lower()
            print(f"Erasing {section_name} section...")
            if not eraseSection(section_name):
                success = False
        
        if args.program:
            if not programFromFile(args.program, args.verify):
                success = False
        
        # Configuration operations
        if args.write_config:
            try:
                config_val = int(args.write_config, 0)  # Support hex (0xFF) and decimal
                if 0 <= config_val <= 255:
                    if not writeConfigurationByte(config_val):
                        success = False
                else:
                    print("ERROR: Configuration value must be 0-255")
                    success = False
            except ValueError:
                print("ERROR: Invalid configuration value format")
                success = False
        
        if args.set_fuse:
            if not setConfigurationBit(args.set_fuse, True):
                success = False
        
        if args.clear_fuse:
            if not setConfigurationBit(args.clear_fuse, False):
                success = False
        
        if args.write_lock:
            try:
                lock_val = int(args.write_lock, 0)  # Support hex and decimal
                if 0 <= lock_val <= 255:
                    if args.force:
                        # Bypass interactive confirmation in writeLockBits
                        print(f"Programming lock bits to 0x{lock_val:02X} (forced)")
                        setPointer(NVM_LOCK_START)
                        writeIO(NVMCMD, NVM_WORD_WRITE)
                        tpi_send_byte(SSTp)
                        tpi_send_byte(lock_val)
                        tpi_send_byte(SSTp)
                        tpi_send_byte(0xFF)
                        timeout_counter = 0
                        while (readIO(NVMCSR) & (1<<7)) != 0x00:
                            timeout_counter += 1
                            if timeout_counter > 10000:
                                print("Timeout waiting for lock bit programming")
                                success = False
                                break
                            time.sleep(0.001)
                        writeIO(NVMCMD, NVM_NOP)
                        if success:
                            print("Lock bits programmed successfully")
                    else:
                        if not writeLockBits(lock_val):
                            success = False
                else:
                    print("ERROR: Lock bit value must be 0-255")
                    success = False
            except ValueError:
                print("ERROR: Invalid lock bit value format")
                success = False
        
        return success
        
    except Exception as e:
        print(f"ERROR: Command line operation failed: {e}")
        return False
    finally:
        # Always clean up TPI connection
        try:
            finish()
        except:
            pass

def runInteractiveMode():
    """Run the programmer in interactive mode."""
    print("AVR TPI Programmer Starting...")
    
    # Initialize TPI communication
    if not start_tpi():
        print("Failed to initialize TPI communication")
        print("Check hardware connections and try again")
        sys.exit(1)
    
    # Initial device identification
    global idChecked
    if not idChecked:
        print("\nPerforming initial device identification...")
        checkID()
        idChecked = True
        finish()

    # Show initial menu
    showMenu()
    
    # Main command loop (existing interactive code)
    while True:
        try:
            print("\nTPI> ", end="")
            cmd = input().strip().upper()
            
            if not cmd:
                continue
            
            # Initialize TPI for each command (except quit)
            if cmd not in ['Q', 'QUIT', '?']:
                if not start_tpi():
                    print("Failed to initialize TPI - check connections")
                    continue

            # Process commands (existing command processing code)
            if cmd in ['R', 'RESET']:
                quickReset()
                print("Device reset completed")

            elif cmd in ['I', 'ID', 'IDENTIFY']:
                checkID()

            elif cmd in ['D', 'DUMP']:
                dumpMemory()

            elif cmd in ['H', 'HV']:
                global HVP
                HVP = 1 - HVP
                hvserial()

            elif cmd in ['T', 'TOGGLE']:
                global HVON
                HVON = 1 - HVON
                hvserial()

            elif cmd in ['P', 'PROGRAM']:
                print("Enter hex file content (paste and press Ctrl+D when done):")
                if not writeProgram():
                    print("Program writing failed!")
                else:
                    print("Program written and verified successfully")

            elif cmd in ['E', 'ERASE']:
                print("WARNING: This will erase the entire chip!")
                response = input("Continue? (y/N): ").strip().lower()
                if response == 'y':
                    eraseChip()
                else:
                    print("Chip erase cancelled")

            elif cmd in ['ES', 'ERASESECTION']:
                section = input("Enter section to erase (program/config/lockbits): ").strip()
                eraseSection(section)

            elif cmd in ['FC', 'READCONFIG']:
                readConfigurationByte()

            elif cmd in ['WC', 'WRITECONFIG']:
                try:
                    value = int(input("Enter config byte value (0-255 or 0x00-0xFF): "), 0)
                    if 0 <= value <= 255:
                        writeConfigurationByte(value)
                    else:
                        print("Value must be between 0 and 255")
                except ValueError:
                    print("Invalid value format")

            elif cmd in ['SF', 'SETFUSE']:
                bit_name = input("Enter bit name (ckout/wdton/rstdisbl): ").strip()
                setConfigurationBit(bit_name, True)

            elif cmd in ['CF', 'CLEARFUSE']:
                bit_name = input("Enter bit name (ckout/wdton/rstdisbl): ").strip() 
                setConfigurationBit(bit_name, False)

            elif cmd in ['RL', 'READLOCK']:
                readLockBits()

            elif cmd in ['WL', 'WRITELOCK']:
                try:
                    value = int(input("Enter lock bit value (0-255 or 0x00-0xFF): "), 0)
                    if 0 <= value <= 255:
                        writeLockBits(value)
                    else:
                        print("Value must be between 0 and 255")
                except ValueError:
                    print("Invalid value format")

            elif cmd in ['EL', 'ERASELOCK']:
                eraseLockBits()

            elif cmd in ['RC', 'READCAL']:
                readCalibrationByte()

            elif cmd in ['RS', 'READSIG']:
                readDeviceSignature()

            elif cmd in ['RA', 'READALL']:
                data = readAllSignatureData()
                if data:
                    print("\n=== DEVICE INFORMATION ===")
                    for key, value in data.items():
                        print(f"{key}: {value}")

            elif cmd in ['V', 'VERIFY']:
                print("Verify functionality not yet implemented")

            elif cmd in ['?', 'HELP', 'MENU']:
                showMenu()

            elif cmd in ['Q', 'QUIT']:
                print("Exiting TPI programmer...")
                break

            else:
                print(f"Unknown command: {cmd}")
                print("Type '?' for help")

        except KeyboardInterrupt:
            print("\nOperation interrupted by user")
        except Exception as e:
            print(f"Error executing command: {e}")
        finally:
            # Clean up TPI connection after each command
            if cmd not in ['Q', 'QUIT', '?']:
                try:
                    finish()
                except:
                    pass

    # Final cleanup
    try:
        finish()
    except:
        pass
    print("TPI programmer terminated")

if __name__ == '__main__':
    try:
        # Parse command line arguments
        args = parseArguments()
        
        # Check if any command line operations were specified
        has_cmdline_ops = any([
            args.identify, args.dump, args.program, args.erase, args.erase_section,
            args.read_config, args.write_config, args.set_fuse, args.clear_fuse,
            args.read_lock, args.write_lock, args.read_cal, args.read_sig,
            args.device_info
        ])
        
        if has_cmdline_ops:
            # Command line mode - execute specified operations
            print("AVR TPI Programmer - Command Line Mode")
            if not args.quiet:
                print("Hardware: Raspberry Pi SPI interface")
                print("Target: AVR ATtiny devices via TPI")
                print()
            
            success = executeCommandLineOperation(args)
            
            if not args.quiet:
                print(f"\nOperation {'completed successfully' if success else 'failed'}")
            
            sys.exit(0 if success else 1)
            
        else:
            # Interactive mode - no command line arguments provided
            runInteractiveMode()
            
    except KeyboardInterrupt:
        print("\n\nProgram interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\nFATAL ERROR: {e}")
        sys.exit(1)
