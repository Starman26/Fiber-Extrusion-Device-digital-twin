//////////////////////////////////////////////////////////////////////
///////////////////////   FrED - Educational  ////////////////////////
//////////////////////////////////////////////////////////////////////


///////////////////////////////////////////////////
///////////////////// Libraries ///////////////////
///////////////////////////////////////////////////

#include <Arduino.h>
#include "FastAccelStepper.h"
#include <SPI.h>
#include "protocol.h"
#include "packet_parser.h"

PacketParser packetParser;
//I will only use floats and ints, which are atomic on ESP32 (if their tasks run on the same core) to avoid using mutexes


///////////////////////////////////////////////////
///////////////////// Variables ///////////////////
///////////////////////////////////////////////////


static const TickType_t COMM_HEARTBEAT_TIMEOUT_TICKS =
    pdMS_TO_TICKS(500);

static const TickType_t COMM_WATCHDOG_PERIOD_TICKS =
    pdMS_TO_TICKS(50);

volatile TickType_t lastValidPacketTick = 0;

volatile bool communicationEstablished = false;
volatile bool communicationFault = false;

TaskHandle_t CommunicationWatchdogTaskHandle = NULL;

volatile bool temperatureControlActive = false;
volatile bool motorControlActive = false;
volatile bool diameterControlActive = false;


TaskHandle_t CommTaskHandle = NULL;


///////////////////// Fiber Feeding ///////////////////

///////////////////Input Stepper
#define DIR_Feed 14
#define STEP_Feed 27
const float SPR_Feed = 200.0f;
const float microsteps_Feed = 8.0f;
volatile float extruderRPM = 0.35f;
volatile bool extruderActive = false;

//const float RPM_Feed = 0.35f;
const int accel_Feed = 10000;
//float SpeedInHz_Feed = (RPM_Feed/60)*(SPR_Feed*microsteps_Feed);
volatile bool FeedForward = false;
volatile bool FeedBackward = false;
//task
FastAccelStepperEngine engine;
FastAccelStepper *stepperFeed = nullptr;


///////////////////Heat Blocks
#define Heat 13
const int heatPWMFreq = 1000; //10Hz, Marlin uses 7Hz for Hotends, so this seems reasonable
const int heatPWMRes = 8; //8 bit resolution, we don't need more for this...
volatile uint8_t heatDuty = 0;

///////////////////Thermistor
#define Therm 39
const float VCC = 3.3;
const float R = 100000.0; //2200
const float RT0 = 100000.0;
const float T0_Therm = 298.15; 
const float B = 3950.0;

///////////////////Temp Control
volatile float targetTemp = 120.0; //Celsius
float Kp_Temp = 1.0; //0.1 jala muy bien
float Ki_Temp = 0.05; //15
float Kd_Temp = 0.3; //50
float integral_Temp = 0.0;
float prev_Temp = 0.0f;
const int PWM_Temp_MAX = 15;
const int PWM_Temp_MIN = 0;
const float PID_DT_Temp = 0.2; //200ms
//task
TaskHandle_t PIDTempTaskHandle = NULL;


///////////////////// Fiber Cooling ///////////////////

///////////////////Fan Speed
#define Fans 17
const int fansPWMFreq = 1000; //30000 Let's try 25KHz and see what happens...
const int fansPWMRes = 8; //8 bit resolution, we don't need more for this...
volatile int fanDuty = 255;


///////////////////// Fiber Measurement ///////////////////

///////////////////Diameter Measurement
volatile bool Diam_valid = false;


///////////////////// Fiber Drawing ///////////////////

///////////////////DC Motor & Encoder
#define DCMOTOR 25
const int motorPWMFreq = 1000; //Let's try 5KHz and see what happens...
const int motorPWMRes = 8; //8 bit resolution, we don't need more for this...
volatile int motorDuty = 0;

///////////////////Encoder Counter
#define PIN_MISO 19
#define PIN_MOSI 23
#define PIN_SCK  18
#define PIN_CS   5
static int32_t prevCount = 0;
static bool firstRun = true;

///////////////////Motor Control
volatile float targetRPM = 30.0;
float Kp_Motor = 1.5;
float Ki_Motor = 0.8;
float Kd_Motor = 0.0;
float integral_Motor = 0.0;
const int PWM_Motor_MAX = 255;
const int PWM_Motor_MIN = 0;
const float PID_DT_Motor = 0.01; //10ms
//const float COUNTS_PER_REV = 1210.0f; //From DC Motor Tests/Calibration
const float COUNTS_PER_REV = 4704.0f; //From DC Motor Tests/Calibration
float filteredRPM = 0.0f;
float rpm = 0.0f;
float prev_RPM = 0.0f;
float output_Motor = 0.0f;

//SPI
SPIClass spi(VSPI);
static const SPISettings LS_SPI(1000000, MSBFIRST, SPI_MODE0);

// ---- LS7366R instruction format ----
// IR byte: [7:6]=cmd, [5:3]=reg, [2:0]=0
enum Cmd : uint8_t { CLR=0b00, RD=0b01, WR=0b10, LOAD=0b11 };
enum Reg : uint8_t { MDR0=0b001, MDR1=0b010, DTR=0b011, CNTR=0b100, OTR=0b101, STR=0b110 };
static inline uint8_t IR(Cmd cmd, Reg reg) { return (uint8_t(cmd) << 6) | (uint8_t(reg) << 3); }
//task
TaskHandle_t PIDMotorTaskHandle = NULL;

///////////////////Diameter Control
volatile float targetDiameter = 0.90f;
volatile float filteredDiam = 0.0f;
float Kp_Diam = 30.0;
float Ki_Diam = 0.0;
float Kd_Diam = 10.0;
float integral_Diam = 0.0;
const float PID_DT_Diam = 2.0; //10ms
volatile float Diameter = 0.0;
float prev_Diam = 0.0f;
const float RPM_Diam_MAX = 60;
const float RPM_Diam_MIN = 1.0;
float baseRPM = 30.0;
//task
TaskHandle_t PIDDiameterTaskHandle = NULL;

///////////////////Serial Communication
//task
//task

///////////////////UART2 (Raspberry Pi Communication)


////////////////////////// Extra ////////////////////////

///////////////////PWM Expansion
#define Exp 16
const int expPWMFreq = 1000; //Let's try 25KHz and see what happens...
const int expPWMRes = 8; //8 bit resolution, we don't need more for this...
volatile int expDuty = 255;



// ///////////////////////////////////////////////////////////////
// ///////////////////// Serial Comm Functions ///////////////////
// ///////////////////////////////////////////////////////////////



///////////////////////////////////////////////////////
///////////////////// SPI Functions ///////////////////
///////////////////////////////////////////////////////

static inline void beginTxn() {
  spi.beginTransaction(LS_SPI);
  digitalWrite(PIN_CS, LOW);
}
static inline void endTxn() {
  digitalWrite(PIN_CS, HIGH);
  spi.endTransaction();
}

void write1(Reg reg, uint8_t v) {
  beginTxn();
  spi.transfer(IR(WR, reg));
  spi.transfer(v);
  endTxn();
}

uint8_t read1(Reg reg) {
  beginTxn();
  spi.transfer(IR(RD, reg));
  uint8_t v = spi.transfer(0x00);
  endTxn();
  return v;
}

void clearReg(Reg reg) {
  beginTxn();
  spi.transfer(IR(CLR, reg));
  endTxn();
}

// RD CNTR transfers CNTR->OTR then shifts out OTR (4 bytes here)
int32_t readCounter4() {
  uint8_t b0, b1, b2, b3;
  beginTxn();
  spi.transfer(IR(RD, CNTR));
  b0 = spi.transfer(0x00);
  b1 = spi.transfer(0x00);
  b2 = spi.transfer(0x00);
  b3 = spi.transfer(0x00);
  endTxn();

  return (int32_t(b0) << 24) | (int32_t(b1) << 16) | (int32_t(b2) << 8) | int32_t(b3);
}

static inline int clampInt(int x, int lo, int hi) {
  if (x < lo) return lo;
  if (x > hi) return hi;
  return x;
}


///////////////////////////////////////////////////////
/////////////////// Custom Functions //////////////////
///////////////////////////////////////////////////////

void resetPIDStates()
{
    integral_Diam = 0.0f;

    prev_Diam = Diameter;
}

///////////////////////////////////////////////////
///////////////////// FAULT LAYER /////////////////
///////////////////////////////////////////////////
// Fault injection for the digital-twin study (PACKET_SET_FAULT). A fault enters where the real one would:
//   heater / motor power   scaled AFTER the PID output limit (the PID cannot make up for it by asking for more)
//   motor load             a constant taken from the motor PWM after the limit (like a friction torque)
//   encoder                counts dropped and samples corrupted BEFORE the speed PID
//   thermistor             offset added to the reading BEFORE the temperature PID and in STATUS
//   feed                   stepper speed scaled, steady or surging (low for a third of each period, high for the rest)
//   fan                    PWM scaled
// STATUS keeps reporting the controller's own commands (heatDuty, motorDuty, fanDuty, extruder rpm): the operator
// sees what the controller asked for, not what the fault did. Flag bit 5 of STATUS says a fault is active.
// Closed loop only for heater and motor; in open loop the Pi scales the duty it sends.
// The fault ends by itself: clear packet, STOP_ALL, communication loss, its maximum time, or the true (unbiased)
// temperature passing FAULT_TRUE_TEMP_MAX. With no fault active every output is exactly the stock firmware's.
volatile bool faultActive = false;
volatile float faultHeaterScale = 1.0f;     // heater PWM factor, 0..1
volatile float faultMotorScale = 1.0f;      // motor PWM factor, 0..1
volatile float faultMotorOffset = 0.0f;     // PWM counts taken from the motor, 0..255
volatile float faultEncoderKeep = 1.0f;     // fraction of encoder counts kept, 0.5..1
volatile float faultEncoderGlitch = 0.0f;   // probability that a 10 ms speed sample reads x1.5-x4, 0..0.25
volatile float faultTempOffset = 0.0f;      // C added to the thermistor reading, 0..20 (never negative: that overheats)
volatile float faultFeedScale = 1.0f;       // stepper speed factor, 0..1
volatile float faultFanScale = 1.0f;        // fan PWM factor, 0..1
volatile float faultSurgePeriod = 0.0f;     // s, 0 = steady feed
volatile float faultSurgeLow = 1.0f;        // feed factor for the first third of each period, 0..1
volatile float faultSurgeHigh = 1.0f;       // feed factor for the rest, 1..2
volatile TickType_t faultStartTick = 0;
volatile TickType_t faultMaxTicks = 0;
volatile float trueTemp = 0.0f;             // filtered thermistor reading without the fault offset
volatile bool fanActive = false;
float appliedFeedFactor = 1.0f;
const float FAULT_TRUE_TEMP_MAX = 160.0f;   // C
const uint16_t FAULT_MAX_S = 600;

float extruderRPMToHz(float rpm);

float faultRandom() // 0..1
{
    return (float)(esp_random() >> 8) / 16777216.0f;
}

float faultFeedFactor()
{
    if (!faultActive)
    {
        return 1.0f;
    }

    float k = faultFeedScale;

    if (faultSurgePeriod > 0.0f)
    {
        const float elapsed = (float)(xTaskGetTickCount() - faultStartTick) * portTICK_PERIOD_MS / 1000.0f;
        const float phase = fmodf(elapsed, faultSurgePeriod);
        k *= (phase < faultSurgePeriod / 3.0f) ? faultSurgeLow : faultSurgeHigh;
    }

    return k;
}

// Extruder speed with the fault factor. extruderRPM (reported) is not touched.
void applyFeedSpeed()
{
    if (stepperFeed == nullptr)
    {
        return;
    }

    const float k = faultFeedFactor();
    appliedFeedFactor = k;

    if (!extruderActive || extruderRPM <= 0.0f)
    {
        stepperFeed->stopMove();
        return;
    }

    const float speedHz = extruderRPMToHz(extruderRPM);

    if (k == 1.0f)
    {
        stepperFeed->setSpeedInHz(speedHz); // stock path (whole Hz)
        stepperFeed->runBackward(); // extruder direction reversed (was runForward)
        return;
    }

    // relative to the speed the stock path really gives (whole Hz), in mHz so that small factors are not rounded away
    const uint32_t milliHz = (uint32_t)((float)((uint32_t)speedHz) * 1000.0f * k);

    if (milliHz == 0)
    {
        stepperFeed->stopMove();
        return;
    }

    stepperFeed->setSpeedInMilliHz(milliHz);
    stepperFeed->runBackward();
}

void applyFan()
{
    float duty = fanActive ? (float)fanDuty : 0.0f;

    if (faultActive)
    {
        duty *= faultFanScale;
    }

    ledcWrite(Fans, (int)duty);
}

// Back to no fault. Does not touch the outputs: the callers do.
void resetFault()
{
    faultActive = false;
    faultHeaterScale = 1.0f;
    faultMotorScale = 1.0f;
    faultMotorOffset = 0.0f;
    faultEncoderKeep = 1.0f;
    faultEncoderGlitch = 0.0f;
    faultTempOffset = 0.0f;
    faultFeedScale = 1.0f;
    faultFanScale = 1.0f;
    faultSurgePeriod = 0.0f;
    faultSurgeLow = 1.0f;
    faultSurgeHigh = 1.0f;
}

void clearFault()
{
    resetFault();
    applyFeedSpeed();
    applyFan();
}

// Called from the communication task every pass: time limit, temperature guard, surging.
void serviceFault()
{
    if (!faultActive)
    {
        return;
    }

    if ((xTaskGetTickCount() - faultStartTick) > faultMaxTicks || trueTemp > FAULT_TRUE_TEMP_MAX)
    {
        clearFault();
        return;
    }

    if (faultFeedFactor() != appliedFeedFactor)
    {
        applyFeedSpeed();
    }
}


///////////////////////////////////////////////
///////////////////// Tasks ///////////////////
///////////////////////////////////////////////

///////////////////Temp Control
void PIDTempTask(void *parameter) {

  const TickType_t periodTemp = pdMS_TO_TICKS(PID_DT_Temp * 1000); 
  TickType_t lastWakeTimeTemp = xTaskGetTickCount();

  float filteredTemp = 0.0f;
  const float alphaTemp = 0.3f; // Filtro pasabajas para el termistor
  float trueFilteredTemp = 0.0f; // FAULT LAYER: the reading without the fault offset
  float heatDither = 0.0f;       // FAULT LAYER: fraction of a PWM count carried to the next cycle

  for (;;) {
    
    float raw_adc = analogRead(Therm);
    float Temp;

    if (raw_adc <= 10.0f) { 
      Temp = 10.0; 
    } else {
      float voltage_read = raw_adc * VCC / 4095.0;
      voltage_read = constrain(voltage_read, 0.05, VCC - 0.05);

      float resistance = ((VCC - voltage_read) * R) / voltage_read;
      float ln = log(resistance / RT0);
      float temp_kelvin = 1.0 / ((ln / B) + (1.0 / T0_Therm));
      Temp = temp_kelvin - 273.15;
    }

    // FAULT LAYER: thermistor bias, before the filter and the PID
    trueFilteredTemp += alphaTemp * (Temp - trueFilteredTemp);
    trueTemp = trueFilteredTemp;
    if (faultActive)
    {
        Temp += faultTempOffset;
    }

    filteredTemp += alphaTemp * (Temp - filteredTemp); 

    // ---------------------------------------------------------
    // PID inactive → do not control heater
    // ---------------------------------------------------------

    if (!temperatureControlActive)
    {
        integral_Temp = 0.0f;
        prev_Temp = filteredTemp;

        vTaskDelayUntil(
            &lastWakeTimeTemp,
            periodTemp
        );

        continue;
    }

    // ---------------------------------------------------------
    // Temperature PID
    // ---------------------------------------------------------
    
    float output_Temp = 0.0f;

    if (filteredTemp >= (targetTemp + 10.0f) ) {
      // REGLA 2: Arriba o igual a 290°C, apagado total para enfriar
      output_Temp = (float)PWM_Temp_MIN;
    } else{

      float errorTemp = targetTemp - filteredTemp;
    
      integral_Temp += errorTemp * PID_DT_Temp;
      
      integral_Temp = constrain(integral_Temp, -50.0f, 50.0f);
      
      float derivative_Temp = (filteredTemp - prev_Temp) / PID_DT_Temp;
      prev_Temp = filteredTemp;

      float u_Temp = (Kp_Temp * errorTemp) + (Ki_Temp * integral_Temp) - (Kd_Temp * derivative_Temp);

      output_Temp = constrain(u_Temp, (float)PWM_Temp_MIN, (float)PWM_Temp_MAX);

    }

    // if(filteredTemp < 60) {
    //   output_Temp = 2;
    // } else{
    //    output_Temp = 0;
    // }

  
    // FAULT LAYER: heater power loss after the limit. 15 counts leave no room to scale, so the fraction of a count
    // is carried over to the next 200 ms cycle (the block's time constant is minutes).
    if (faultActive && faultHeaterScale < 1.0f)
    {
        heatDither += output_Temp * faultHeaterScale;
        const int counts = (int)heatDither;
        heatDither -= (float)counts;
        ledcWrite(Heat, counts);
    }
    else
    {
        heatDither = 0.0f;
        ledcWrite(Heat, (int)output_Temp);
    }
    heatDuty = (uint8_t)output_Temp; // TWIN FIX: STATUS reports the PID output

    
    // Serial.print(targetTemp, 2); Serial.print(" "); 
    // Serial.print(Temp, 2); Serial.print(" ");
    // Serial.print(filteredTemp, 2); Serial.print(" ");
    // Serial.print(output_Temp, 2); Serial.print(" ");
    // //Serial.print(RPM_Cap, 3); Serial.print(" ");
    // //Serial.print(TopDiameter, 3); Serial.print(" ");
    // //Serial.print(targetTopDiameter, 3); Serial.print(" ");
    // //Serial.print(BotDiameter, 3); Serial.print(" ");
    // // //Serial.print(SpeedInHz_Feed, 2); Serial.print(" ");
    // // //Serial.print(SpeedInHz_Cap, 2); Serial.print(" ");

    // Serial.print(targetRPM, 2); Serial.print(" "); 
    // Serial.print(rpm, 2); Serial.print(" ");
    // Serial.print(output_Motor, 2); Serial.print(" ");
    // //Serial.print(filteredRPM, 2); Serial.print(" ");

    // Serial.print(targetDiameter, 2); Serial.print(" ");
    // Serial.println(Diameter, 2);


    //Serial.println(output_Motor);


    //Serial.println(output_Temp); 

    vTaskDelayUntil(&lastWakeTimeTemp, periodTemp);
  }
}


///////////////////Motor Control
void PIDMotorTask(void *parameter) {

  const TickType_t periodMotor = pdMS_TO_TICKS(PID_DT_Motor*1000); //10ms
  TickType_t lastWakeTimeMotor = xTaskGetTickCount();

  //float filteredRPM = 0.0f;
  const float alphaRPM = 0.2f;
  float encoderCarry = 0.0f; // FAULT LAYER: fraction of a count carried to the next sample

  for (;;) {

    //1st - Read and filter Encoder Counter
    int32_t currentCount = readCounter4();

    if (firstRun) {
        prevCount = currentCount;
        firstRun = false;
    }

    int32_t deltaCount = currentCount - prevCount;
    prevCount = currentCount;

    // FAULT LAYER: encoder count loss, before the speed is computed
    if (faultActive && faultEncoderKeep < 1.0f)
    {
        encoderCarry += (float)deltaCount * faultEncoderKeep;
        const int32_t kept = (int32_t)encoderCarry;
        encoderCarry -= (float)kept;
        deltaCount = kept;
    }
    else
    {
        encoderCarry = 0.0f;
    }

    rpm = ((float)deltaCount / COUNTS_PER_REV) / PID_DT_Motor * 60.0f;

    rpm = fabsf(rpm);

    // FAULT LAYER: read error, this sample reads x1.5-x4 (seen by the PID and by STATUS)
    if (faultActive && faultEncoderGlitch > 0.0f && faultRandom() < faultEncoderGlitch)
    {
        rpm *= 1.5f + 2.5f * faultRandom();
    }
    //filteredRPM += alphaRPM * (rpm - filteredRPM); //1st order Low Pass Filter

    
    // ---------------------------------------------------------
    // PID inactive → do not control motor
    // ---------------------------------------------------------

    if (!motorControlActive)
    {
        integral_Motor = 0.0f;
        prev_RPM = rpm;
        output_Motor = 0.0f;

        vTaskDelayUntil(
            &lastWakeTimeMotor,
            periodMotor
        );

        continue;
    }


    // ---------------------------------------------------------
    // Motor PID
    // ---------------------------------------------------------
    
    //2nd - Actual PID loop, example without anti integral wind up
    //float errorRPM = targetRPM - filteredRPM;
    float errorRPM = targetRPM - rpm;

    integral_Motor += errorRPM * PID_DT_Motor;

    //float derivative_Motor = (filteredRPM - prev_RPM) / PID_DT_Motor; //We use derivative on measurement instead of derivative on error for smoother behavior on setpoint changes (No 'Derivative Kick')
    //prev_RPM = filteredRPM;

    float derivative_Motor = (rpm - prev_RPM) / PID_DT_Motor; //We use derivative on measurement instead of derivative on error for smoother behavior on setpoint changes (No 'Derivative Kick')
    prev_RPM = rpm;

    output_Motor =
        Kp_Motor * errorRPM +
        Ki_Motor * integral_Motor - //We use -Kd since we are calculating the derivative term based on the measured process variable, not error
        Kd_Motor * derivative_Motor;

    output_Motor = constrain(output_Motor, PWM_Motor_MIN, PWM_Motor_MAX);

    // FAULT LAYER: weak drive (factor) and extra load (constant), after the limit
    float appliedMotor = output_Motor;
    if (faultActive)
    {
        appliedMotor = constrain(output_Motor * faultMotorScale - faultMotorOffset, (float)PWM_Motor_MIN, (float)PWM_Motor_MAX);
    }
    ledcWrite(DCMOTOR, appliedMotor);
    motorDuty = (int)output_Motor; // TWIN FIX: STATUS reports the PID output

    vTaskDelayUntil(&lastWakeTimeMotor, periodMotor);
  }
}



void sendAck(uint8_t sequence, uint8_t acknowledgedType)
{
    uint8_t payload[1];

    payload[0] = acknowledgedType;

    uint8_t frame[16];

    size_t frameLength = encodePacket(
        PACKET_ACK,
        sequence,
        payload,
        1,
        frame
    );

    Serial.write(frame, frameLength);
}

void sendNack(
    uint8_t sequence,
    uint8_t packetType,
    uint8_t reason
)
{
    uint8_t payload[2];

    payload[0] = packetType;
    payload[1] = reason;

    uint8_t frame[16];

    size_t frameLength = encodePacket(
        PACKET_NACK,
        sequence,
        payload,
        2,
        frame
    );

    Serial.write(frame, frameLength);
}

void enterSafeState()
{
    // --------------------------------------------------------
    // Extruder
    // --------------------------------------------------------

    if (stepperFeed != nullptr)
    {
        stepperFeed->stopMove();
    }

    // --------------------------------------------------------
    // Direct outputs
    // --------------------------------------------------------

    resetFault(); // FAULT LAYER: no fault survives a stop or a communication loss
    fanActive = false;

    ledcWrite(Fans, 0);
    ledcWrite(Heat, 0);
    ledcWrite(DCMOTOR, 0);

    fanDuty = 0;
    heatDuty = 0;
    motorDuty = 0;

    // --------------------------------------------------------
    // Closed-loop controllers
    // --------------------------------------------------------

    extruderActive = false;
    temperatureControlActive = false;
    motorControlActive = false;
    diameterControlActive = false;
}

void CommunicationWatchdogTask(void *parameter)
{
    for (;;)
    {
        TickType_t now = xTaskGetTickCount();

        if (communicationEstablished)
        {
            TickType_t elapsed = now - lastValidPacketTick;

            if (elapsed > COMM_HEARTBEAT_TIMEOUT_TICKS)
            {
                if (!communicationFault)
                {
                    communicationFault = true;

                    //Serial.println("FAULT: Communication timeout");

                    enterSafeState();
                }
            }
        }

        vTaskDelay(COMM_WATCHDOG_PERIOD_TICKS);
    }
}


uint16_t readUInt16LE(const uint8_t *data)
{
    return
        ((uint16_t)data[0]) |
        ((uint16_t)data[1] << 8);
}


uint32_t readUInt32LE(const uint8_t *data)
{
    return
        ((uint32_t)data[0]) |
        ((uint32_t)data[1] << 8) |
        ((uint32_t)data[2] << 16) |
        ((uint32_t)data[3] << 24);
}




void handleSetFan(const FredPacket &packet)
{
    if (packet.length != 2)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );
        return;
    }

    const bool active = packet.payload[0] != 0;
    const uint8_t duty = packet.payload[1];

    fanDuty = duty;
    fanActive = active;

    applyFan(); // FAULT LAYER: stock behaviour when no fault is active

    sendAck(packet.sequence, packet.type);
}

float extruderRPMToHz(float rpm)
{
    return (rpm / 60.0f) * (SPR_Feed * microsteps_Feed);
}


void handleSetExtruder(const FredPacket &packet)
{
    if (packet.length != 5)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );
        return;
    }

    const bool active = packet.payload[0] != 0;

    const uint32_t rpmScaled =
        readUInt32LE(&packet.payload[1]);

    const float rpm =
        rpmScaled / 1000.0f;

    // Reject impossible values.
    if (rpm < 0.0f || rpm > 100.0f)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );
        return;
    }

    extruderRPM = rpm;
    extruderActive = active;

    applyFeedSpeed(); // FAULT LAYER: stock behaviour when no fault is active

    sendAck(packet.sequence, packet.type);
}


void handleSetSpooler(const FredPacket &packet)
{
    if (packet.length != 2)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );
        return;
    }

    const bool active = packet.payload[0] != 0;
    const uint8_t duty = packet.payload[1];

    motorDuty = duty;

    if (active)
    {
        ledcWrite(DCMOTOR, motorDuty);
    }
    else
    {
        ledcWrite(DCMOTOR, 0);
    }

    sendAck(packet.sequence, packet.type);
}


void handleSetHeater(const FredPacket &packet)
{
    if (packet.length != 2)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );
        return;
    }

    const bool active = packet.payload[0] != 0;
    const uint8_t duty = packet.payload[1];

    heatDuty = duty;

    if (active)
    {
        ledcWrite(Heat, heatDuty);
    }
    else
    {
        ledcWrite(Heat, 0);
    }

    sendAck(packet.sequence, packet.type);
}

void handleSetTemperaturePID(const FredPacket &packet)
{
    if (packet.length != 17)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );
        return;
    }

    const bool active = packet.payload[0] != 0;

    const uint32_t targetScaled =
        readUInt32LE(&packet.payload[1]);

    const uint32_t kpScaled =
        readUInt32LE(&packet.payload[5]);

    const uint32_t kiScaled =
        readUInt32LE(&packet.payload[9]);

    const uint32_t kdScaled =
        readUInt32LE(&packet.payload[13]);

    targetTemp = targetScaled / 100.0f;

    Kp_Temp = kpScaled / 1000.0f;
    Ki_Temp = kiScaled / 1000.0f;
    Kd_Temp = kdScaled / 1000.0f;

    temperatureControlActive = active;

    if (!active)
    {
        integral_Temp = 0.0f;
        ledcWrite(Heat, 0);
        heatDuty = 0; // TWIN FIX
    }

    sendAck(packet.sequence, packet.type);
}





void handleSetDiameterPID(const FredPacket &packet)
{
    if (packet.length != 17)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );
        return;
    }

    const bool active = packet.payload[0] != 0;

    const uint32_t targetScaled =
        readUInt32LE(&packet.payload[1]);

    const uint32_t kpScaled =
        readUInt32LE(&packet.payload[5]);

    const uint32_t kiScaled =
        readUInt32LE(&packet.payload[9]);

    const uint32_t kdScaled =
        readUInt32LE(&packet.payload[13]);

    targetDiameter =
        targetScaled / 10000.0f;

    Kp_Diam = kpScaled / 1000.0f;
    Ki_Diam = kiScaled / 1000.0f;
    Kd_Diam = kdScaled / 1000.0f;

    diameterControlActive = active;

    if (!active)
    {
        integral_Diam = 0.0f;
    }

    sendAck(packet.sequence, packet.type);
}


void handleSetDiameterControl(const FredPacket &packet)
{
    if (packet.length != 4)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );

        return;
    }

    const uint32_t diameterScaled =
        readUInt32LE(
            &packet.payload[0]
        );

    Diameter =
        diameterScaled / 10000.0f;

    sendAck(
        packet.sequence,
        packet.type
    );
}





uint32_t floatToUInt32(float value, float scale)
{
    if (value <= 0.0f)
        return 0;

    return (uint32_t)roundf(value * scale);
}

void sendStatus()
{
    uint8_t payload[28];

    // ------------------------------------------------------------
    // Control / measurement values
    // ------------------------------------------------------------

    uint32_t targetRPMScaled =
        floatToUInt32(targetRPM, 1000.0f);

    uint32_t rpmScaled =
        floatToUInt32(rpm, 1000.0f);

    uint32_t diameterScaled =
        floatToUInt32(Diameter, 10000.0f);

    uint32_t targetDiameterScaled =
        floatToUInt32(targetDiameter, 10000.0f);

    // ------------------------------------------------------------
    // Temperature
    // ------------------------------------------------------------

    float raw_adc = analogRead(Therm);

    float temperature = 10.0f;

    if (raw_adc > 10.0f)
    {
        float voltage_read =
            raw_adc * VCC / 4095.0f;

        voltage_read =
            constrain(
                voltage_read,
                0.05f,
                VCC - 0.05f
            );

        float resistance =
            ((VCC - voltage_read) * R) /
            voltage_read;

        float ln =
            log(resistance / RT0);

        float temp_kelvin =
            1.0f /
            ((ln / B) + (1.0f / T0_Therm));

        temperature =
            temp_kelvin - 273.15f;
    }

    if (faultActive)
    {
        temperature += faultTempOffset; // FAULT LAYER: the operator sees the biased reading
    }

    uint32_t temperatureScaled =
        floatToUInt32(temperature, 100.0f);

    uint32_t targetTempScaled =
        floatToUInt32(targetTemp, 100.0f);

    // ------------------------------------------------------------
    // Pack uint32 values
    // ------------------------------------------------------------

    memcpy(
        &payload[0],
        &targetRPMScaled,
        4
    );

    memcpy(
        &payload[4],
        &rpmScaled,
        4
    );

    memcpy(
        &payload[8],
        &diameterScaled,
        4
    );

    memcpy(
        &payload[12],
        &targetDiameterScaled,
        4
    );

    memcpy(
        &payload[16],
        &temperatureScaled,
        4
    );

    memcpy(
        &payload[20],
        &targetTempScaled,
        4
    );

    // ------------------------------------------------------------
    // PWM outputs
    // ------------------------------------------------------------

    payload[24] = heatDuty;
    payload[25] = (uint8_t)motorDuty;
    payload[26] = (uint8_t)fanDuty;

    // ------------------------------------------------------------
    // State flags
    // ------------------------------------------------------------

    uint8_t flags = 0;

    if (extruderActive)
        flags |= (1 << 0);

    if (temperatureControlActive)
        flags |= (1 << 1);

    if (motorControlActive)
        flags |= (1 << 2);

    if (diameterControlActive)
        flags |= (1 << 3);

    if (communicationFault)
        flags |= (1 << 4);

    if (faultActive)
        flags |= (1 << 5); // FAULT LAYER

    payload[27] = flags;

    // ------------------------------------------------------------
    // Encode packet
    // ------------------------------------------------------------

    static uint8_t statusSequence = 0;

    uint8_t frame[35];

    size_t frameLength =
        encodePacket(
            PACKET_STATUS,
            statusSequence++,
            payload,
            sizeof(payload),
            frame
        );

    Serial.write(frame, frameLength);
}



///////////////////Diameter Control
void PIDDiameterTask(void *parameter) {

  const TickType_t periodDiam = pdMS_TO_TICKS(PID_DT_Diam*1000); //10ms
  TickType_t lastWakeTimeDiam = xTaskGetTickCount();

  //float filteredDiam = 0.0f;
  const float alphaDiam = 0.2f;

  for (;;) {


    // ---------------------------------------------------------
    // Diameter control inactive
    // ---------------------------------------------------------

    if (!diameterControlActive)
    {
        integral_Diam = 0.0f;

        prev_Diam = Diameter;

        vTaskDelayUntil(
            &lastWakeTimeDiam,
            periodDiam
        );

        continue;
    }

    // ---------------------------------------------------------
    // Diameter PID
    // ---------------------------------------------------------

    //1st - Read and filter Encoder Counter
    //filteredDiam += alphaDiam * (Diameter - filteredDiameter); //1st order Low Pass Filter

    //2nd - Actual PID loop, example without anti integral wind up
    float errorDiam = targetDiameter - Diameter;

    integral_Diam += errorDiam * PID_DT_Diam;

    float derivative_Diam = (Diameter - prev_Diam) / PID_DT_Diam; //We use derivative on measurement instead of derivative on error for smoother behavior on setpoint changes (No 'Derivative Kick')
    prev_Diam = Diameter;

    float correction =
    Kp_Diam * errorDiam +
    Ki_Diam * integral_Diam -
    Kd_Diam * derivative_Diam;
    
    float output_Diam = baseRPM + correction;

    output_Diam = constrain(output_Diam, RPM_Diam_MIN, RPM_Diam_MAX);

    targetRPM = output_Diam;

    vTaskDelayUntil(&lastWakeTimeDiam, periodDiam);
  }
}


// FAULT LAYER. PACKET_SET_FAULT, 22 bytes, little endian:
//   [0]      1 = set this fault, 0 = clear (the rest is ignored)
//   [1..2]   heater power factor x1000        (0..1000)
//   [3..4]   motor power factor x1000         (0..1000)
//   [5]      motor PWM counts taken           (0..255)
//   [6..7]   encoder counts kept x1000        (500..1000)
//   [8]      encoder read errors per 1000     (0..250)
//   [9..10]  thermistor offset x10 C          (0..200)
//   [11..12] feed factor x1000                (0..1000)
//   [13]     fan factor x100                  (0..100)
//   [14..15] surge period s                   (0 = steady, else 6..600)
//   [16..17] surge low factor x1000           (0..1000)
//   [18..19] surge high factor x1000          (1000..2000)
//   [20..21] maximum duration s               (1..600)
// Anything out of range: NACK, nothing changes.
void handleSetFault(const FredPacket &packet)
{
    if (packet.length != 22)
    {
        sendNack(packet.sequence, packet.type, NACK_INVALID_PAYLOAD);
        return;
    }

    if (packet.payload[0] == 0)
    {
        clearFault();
        sendAck(packet.sequence, packet.type);
        return;
    }

    const uint16_t heater = readUInt16LE(&packet.payload[1]);
    const uint16_t motor = readUInt16LE(&packet.payload[3]);
    const uint8_t motorOffset = packet.payload[5];
    const uint16_t encoderKeep = readUInt16LE(&packet.payload[6]);
    const uint8_t encoderGlitch = packet.payload[8];
    const uint16_t tempOffset = readUInt16LE(&packet.payload[9]);
    const uint16_t feed = readUInt16LE(&packet.payload[11]);
    const uint8_t fan = packet.payload[13];
    const uint16_t surgePeriod = readUInt16LE(&packet.payload[14]);
    const uint16_t surgeLow = readUInt16LE(&packet.payload[16]);
    const uint16_t surgeHigh = readUInt16LE(&packet.payload[18]);
    const uint16_t maxSeconds = readUInt16LE(&packet.payload[20]);

    if (heater > 1000 || motor > 1000 || encoderKeep < 500 || encoderKeep > 1000 || encoderGlitch > 250 ||
        tempOffset > 200 || feed > 1000 || fan > 100 || (surgePeriod != 0 && (surgePeriod < 6 || surgePeriod > 600)) ||
        surgeLow > 1000 || surgeHigh < 1000 || surgeHigh > 2000 || maxSeconds < 1 || maxSeconds > FAULT_MAX_S)
    {
        sendNack(packet.sequence, packet.type, NACK_INVALID_PAYLOAD);
        return;
    }

    faultActive = false; // the tasks see either the old fault off or the whole new one
    faultHeaterScale = heater / 1000.0f;
    faultMotorScale = motor / 1000.0f;
    faultMotorOffset = (float)motorOffset;
    faultEncoderKeep = encoderKeep / 1000.0f;
    faultEncoderGlitch = encoderGlitch / 1000.0f;
    faultTempOffset = tempOffset / 10.0f;
    faultFeedScale = feed / 1000.0f;
    faultFanScale = fan / 100.0f;
    faultSurgePeriod = (float)surgePeriod;
    faultSurgeLow = surgeLow / 1000.0f;
    faultSurgeHigh = surgeHigh / 1000.0f;
    faultMaxTicks = pdMS_TO_TICKS((uint32_t)maxSeconds * 1000);
    faultStartTick = xTaskGetTickCount();
    faultActive = true;

    applyFeedSpeed();
    applyFan();

    sendAck(packet.sequence, packet.type);
}


void CommunicationTask(void *parameter)
{
    const TickType_t statusPeriod =
        pdMS_TO_TICKS(100);

    TickType_t lastStatusTime =
        xTaskGetTickCount();

    for (;;)
    {
        // -------------------------------------------------
        // Receive incoming packets
        // -------------------------------------------------

        while (Serial.available() > 0)
        {
            uint8_t byte =
                (uint8_t)Serial.read();

            if (packetParser.processByte(byte))
            {
                const FredPacket &packet =
                    packetParser.getPacket();

                // -------------------------------------------------
                // Valid packet received
                // -------------------------------------------------

                lastValidPacketTick =
                    xTaskGetTickCount();

                communicationEstablished = true;
                communicationFault = false;

                // -------------------------------------------------
                // Dispatch packet
                // -------------------------------------------------

                if (packet.type == PACKET_HEARTBEAT)
                {
                    sendAck(
                        packet.sequence,
                        packet.type
                    );
                }

                else if (packet.type == PACKET_STOP_ALL)
                {
                    enterSafeState();

                    sendAck(
                        packet.sequence,
                        packet.type
                    );
                }

                else if (packet.type == PACKET_SET_FAN)
                {
                    handleSetFan(packet);
                }

                else if (packet.type == PACKET_SET_EXTRUDER)
                {
                    handleSetExtruder(packet);
                }

                else if (packet.type == PACKET_SET_SPOOLER)
                {
                    handleSetSpooler(packet);
                }

                else if (packet.type == PACKET_SET_HEATER)
                {
                    handleSetHeater(packet);
                }

                else if (packet.type == PACKET_SET_TEMPERATURE_PID)
                {
                    handleSetTemperaturePID(packet);
                }

                else if (packet.type == PACKET_SET_MOTOR_PID)
                {
                    handleSetMotorPID(packet);
                }

                else if (packet.type == PACKET_SET_DIAMETER_PID)
                {
                    handleSetDiameterPID(packet);
                }

                else if (packet.type == PACKET_SET_DIAMETER_CONTROL)
                {
                    handleSetDiameterControl(packet);
                }

                else if (packet.type == PACKET_SET_FAULT)
                {
                    handleSetFault(packet); // FAULT LAYER
                }

                else
                {
                    sendNack(
                        packet.sequence,
                        packet.type,
                        NACK_UNKNOWN_PACKET
                    );
                }
            }
        }

        serviceFault(); // FAULT LAYER: time limit, temperature guard, feed surging

        // -------------------------------------------------
        // Periodic STATUS transmission
        // -------------------------------------------------

        TickType_t now =
            xTaskGetTickCount();

        if (
            communicationEstablished &&
            !communicationFault &&
            (now - lastStatusTime) >= statusPeriod
        )
        {
            sendStatus();

            lastStatusTime = now;
        }

        // -------------------------------------------------
        // Prevent CPU starvation
        // -------------------------------------------------

        vTaskDelay(1);
    }
}


void handleSetMotorPID(const FredPacket &packet)
{
    if (packet.length != 17)
    {
        sendNack(
            packet.sequence,
            packet.type,
            NACK_INVALID_PAYLOAD
        );

        return;
    }

    const bool active =
        packet.payload[0] != 0;

    const uint32_t targetScaled =
        readUInt32LE(
            &packet.payload[1]
        );

    const uint32_t kpScaled =
        readUInt32LE(
            &packet.payload[5]
        );

    const uint32_t kiScaled =
        readUInt32LE(
            &packet.payload[9]
        );

    const uint32_t kdScaled =
        readUInt32LE(
            &packet.payload[13]
        );

    // ------------------------------------------------------------
    // targetRPM ownership
    // ------------------------------------------------------------

    if (!diameterControlActive)
    {
        targetRPM =
            targetScaled / 1000.0f;
    }

    // ------------------------------------------------------------
    // Motor PID gains
    // ------------------------------------------------------------

    Kp_Motor =
        kpScaled / 1000.0f;

    Ki_Motor =
        kiScaled / 1000.0f;

    Kd_Motor =
        kdScaled / 1000.0f;

    motorControlActive =
        active;

    if (!active)
    {
        ledcWrite(
            DCMOTOR,
            0
        );
        motorDuty = 0; // TWIN FIX
    }

    sendAck(
        packet.sequence,
        packet.type
    );
}




///////////////////Serial Communication


///////////////////// Setup ///////////////////
void setup() {

  Serial.begin(115200); //Start USB Serial Comm
  
  delay(500);
  
  //Serial.println();
  //Serial.println("FrED protocol test started");

  engine.init(); //Start FastAccelStepper Library
  stepperFeed = engine.stepperConnectToPin(STEP_Feed);
  stepperFeed->setDirectionPin(DIR_Feed);
  stepperFeed->setAcceleration(accel_Feed);
  //stepperFeed->setSpeedInHz(SpeedInHz_Feed);
  //stepperFeed->runForward();

  pinMode(Therm, INPUT);

  ledcAttach(Heat, heatPWMFreq, heatPWMRes);
  ledcWrite(Heat, 0);
  ledcAttach(DCMOTOR, motorPWMFreq, motorPWMRes);
  ledcWrite(DCMOTOR, 0);

  ledcAttach(Fans, fansPWMFreq, fansPWMRes);
  ledcWrite(Fans, 0);

  pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_CS, HIGH);
  spi.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_CS);

  // ---- Configure LS7366R ----
  // MDR0: x4 quadrature, free-running, index disabled
  const uint8_t mdr0 = 0b00000011;
  // MDR1: 4-byte counter, counting enabled
  const uint8_t mdr1 = 0b00000000;
  write1(MDR0, mdr0);
  write1(MDR1, mdr1);
  clearReg(CNTR);

  enterSafeState();

  xTaskCreatePinnedToCore(
    CommunicationWatchdogTask,
    "CommWatchdog",
    4096,
    NULL,
    3,
    &CommunicationWatchdogTaskHandle,
    1
    );


  xTaskCreatePinnedToCore(
      CommunicationTask,
      "CommunicationTask",
      4096,
      NULL,
      4,
      &CommTaskHandle,
      1
  );

  xTaskCreatePinnedToCore(
    PIDTempTask,          //Task Function
    "PIDTempTask",        //Task Name
    4096,                 //Stack Size (bytes)
    NULL,                 //Parameters
    1,                    //Priority 1 (Lowest) to 5 (Highest)
    &PIDTempTaskHandle,   //Task Handle
    1                     //Core: 1
  );

  xTaskCreatePinnedToCore(
    PIDMotorTask,         //Task Function
    "PIDMotorTask",       //Task Name
    4096,                 //Stack Size (bytes)
    NULL,                 //Parameters
    1,                    //Priority 1 (Lowest) to 5 (Highest)
    &PIDMotorTaskHandle,  //Task Handle
    1                     //Core: 1
  );

  xTaskCreatePinnedToCore(
    PIDDiameterTask,        //Task Function
    "PIDDiameterTask",      //Task Name
    4096,                   //Stack Size (bytes)
    NULL,                   //Parameters
    1,                      //Priority 1 (Lowest) to 5 (Highest)
    &PIDDiameterTaskHandle, //Task Handle
    1                       //Core: 1
  );  

 

}

///////////////////// Loop ///////////////////


void loop()
{
    
}