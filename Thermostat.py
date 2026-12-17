
# CS 350 Final Project - Smart Thermostat
# Student: Demetre Parker
# Description: Raspberry Pi smart thermostat with
# temperature sensor, buttons, LEDs, and UART output.

import time
import math
import board
import adafruit_ahtx0

from datetime import datetime
from enum import Enum
from threading import Lock
from gpiozero import Button, PWMLED

# GPIO pin assignments (BCM numbering)
RED_LED_PIN = 18
BLUE_LED_PIN = 23
MODE_BUTTON_PIN = 24
UP_BUTTON_PIN = 25
DOWN_BUTTON_PIN = 12

DEFAULT_SETPOINT = 72
UART_INTERVAL = 30
UART_PORT = "/dev/ttyS0"
UART_BAUD = 115200


# Thermostat operating states
class ThermostatState(Enum):
    OFF = "off"
    HEAT = "heat"
    COOL = "cool"


class Thermostat:

    def __init__(self):
        # Initialize state machine
        self.state = ThermostatState.OFF
        self.setpoint = DEFAULT_SETPOINT
        self.temperature = None
        self.humidity = None
        self.lock = Lock()

        # Initialize I2C temperature sensor
        self.i2c = board.I2C()
        self.sensor = adafruit_ahtx0.AHTx0(self.i2c)

        # Initialize PWM LEDs
        self.red_led = PWMLED(RED_LED_PIN)
        self.blue_led = PWMLED(BLUE_LED_PIN)

        # Initialize buttons with internal pull-up resistors
        self.mode_button = Button(
            MODE_BUTTON_PIN,
            pull_up=True,
            bounce_time=0.1
        )

        self.up_button = Button(
            UP_BUTTON_PIN,
            pull_up=True,
            bounce_time=0.1
        )

        self.down_button = Button(
            DOWN_BUTTON_PIN,
            pull_up=True,
            bounce_time=0.1
        )

        # Register GPIO button event callbacks
        self.mode_button.when_pressed = self.change_mode
        self.up_button.when_pressed = self.increase_setpoint
        self.down_button.when_pressed = self.decrease_setpoint

        # Initialize UART communication
        self.uart = None

        try:
            import serial

            self.uart = serial.Serial(
                port=UART_PORT,
                baudrate=UART_BAUD,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=1,
                write_timeout=1
            )

            print("UART initialized successfully.")

        except (ImportError, OSError, ValueError) as error:
            print(f"UART unavailable: {error}")
            print("Continuing with local thermostat testing.")

    # Cycle through OFF, HEAT, and COOL states
    def change_mode(self):
        with self.lock:
            if self.state == ThermostatState.OFF:
                self.state = ThermostatState.HEAT

            elif self.state == ThermostatState.HEAT:
                self.state = ThermostatState.COOL

            else:
                self.state = ThermostatState.OFF

            print(f"\nMode changed to: {self.state.value.upper()}")

    # Increase target temperature
    def increase_setpoint(self):
        with self.lock:
            self.setpoint += 1
            print(f"\nSetpoint increased to {self.setpoint} F")

    # Decrease target temperature
    def decrease_setpoint(self):
        with self.lock:
            self.setpoint -= 1
            print(f"\nSetpoint decreased to {self.setpoint} F")

    # Read temperature and humidity through I2C
    def read_sensor(self):
        temperature_c = self.sensor.temperature
        humidity = self.sensor.relative_humidity

        with self.lock:
            self.temperature = temperature_c * 9 / 5 + 32
            self.humidity = humidity

    # Control LED behavior according to thermostat state
    def update_leds(self):
        with self.lock:
            state = self.state
            temperature = self.temperature
            setpoint = self.setpoint

        if temperature is None:
            self.red_led.off()
            self.blue_led.off()
            return

        # Calculate smooth fading brightness
        brightness = (
            1 - math.cos(time.monotonic() * math.pi)
        ) / 2

        if state == ThermostatState.OFF:
            self.red_led.off()
            self.blue_led.off()

        elif state == ThermostatState.HEAT:
            self.blue_led.off()

            if temperature < setpoint:
                self.red_led.value = brightness
            else:
                self.red_led.on()

        elif state == ThermostatState.COOL:
            self.red_led.off()

            if temperature > setpoint:
                self.blue_led.value = brightness
            else:
                self.blue_led.on()

    # Display thermostat information in the terminal
    def display_status(self):
        with self.lock:
            state = self.state
            temperature = self.temperature
            humidity = self.humidity
            setpoint = self.setpoint

        if temperature is None:
            print("Temperature sensor unavailable.")
            return

        current_time = datetime.now().strftime(
            "%m/%d/%Y %I:%M:%S %p"
        )

        if state == ThermostatState.OFF:
            status = "System Off"

        elif state == ThermostatState.HEAT:
            if temperature < setpoint:
                status = "Heating Active"
            else:
                status = "Heating Setpoint Reached"

        else:
            if temperature > setpoint:
                status = "Cooling Active"
            else:
                status = "Cooling Setpoint Reached"

        print("----------------------------------------")
        print(f"Date/Time:    {current_time}")
        print(f"Temperature:  {temperature:.1f} F")
        print(f"Humidity:     {humidity:.1f}%")
        print(f"Setpoint:     {setpoint} F")
        print(f"Mode:         {state.value.upper()}")
        print(f"Status:       {status}")
        print("----------------------------------------", flush=True)

    # Send comma-delimited thermostat data through UART
    def send_uart(self):
        with self.lock:
            if self.temperature is None:
                return

            message = (
                f"{self.state.value},"
                f"{self.temperature:.1f},"
                f"{self.setpoint}\n"
            )

        if self.uart is not None:
            try:
                self.uart.write(message.encode("utf-8"))
                print(f"UART TX: {message.strip()}")

            except OSError as error:
                print(f"UART transmission error: {error}")

        else:
            print(f"UART preview: {message.strip()}")

    # Main thermostat control loop
    def run(self):
        print("\nCS 350 SMART THERMOSTAT")
        print("Black button: Change operating mode")
        print("Red button: Increase setpoint")
        print("Blue button: Decrease setpoint")
        print("Press Ctrl+C to exit.\n")

        next_sensor = 0
        next_display = 0
        next_uart = time.monotonic() + UART_INTERVAL

        try:
            while True:
                now = time.monotonic()

                # Read sensor every two seconds
                if now >= next_sensor:
                    try:
                        self.read_sensor()

                    except (RuntimeError, OSError) as error:
                        with self.lock:
                            self.temperature = None
                            self.humidity = None

                        print(f"Sensor error: {error}")

                    next_sensor = now + 2

                # Continuously update LED brightness
                self.update_leds()

                # Refresh terminal display
                if now >= next_display:
                    self.display_status()
                    next_display = now + 2

                # Send UART data every 30 seconds
                if now >= next_uart:
                    self.send_uart()
                    next_uart = now + UART_INTERVAL

                time.sleep(0.02)

        except KeyboardInterrupt:
            print("\nThermostat shutting down.")

        finally:
            self.cleanup()

    # Release hardware resources
    def cleanup(self):
        self.mode_button.close()
        self.up_button.close()
        self.down_button.close()

        self.red_led.off()
        self.blue_led.off()

        self.red_led.close()
        self.blue_led.close()

        if self.uart is not None:
            self.uart.close()

        self.i2c.deinit()

        print("GPIO and hardware resources released.")


# Start thermostat
if __name__ == "__main__":
    thermostat = Thermostat()
    thermostat.run()
