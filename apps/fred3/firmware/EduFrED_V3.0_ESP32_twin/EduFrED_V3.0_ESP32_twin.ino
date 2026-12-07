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

///////////////////////////////////////////////
///////////////////// Tasks ///////////////////
///////////////////////////////////////////////

///////////////////Temp Control
void PIDTempTask(void *parameter) {

  const TickType_t periodTemp = pdMS_TO_TICKS(PID_DT_Temp * 1000); 
  TickType_t lastWakeTimeTemp = xTaskGetTickCount();

  float filteredTemp = 0.0f;
  const float alphaTemp = 0.3f; // Filtro pasabajas para el termistor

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

  
    ledcWrite(Heat, (int)output_Temp);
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

  for (;;) {

    //1st - Read and filter Encoder Counter
    int32_t currentCount = readCounter4();

    if (firstRun) {
        prevCount = currentCount;
        firstRun = false;
    }

    int32_t deltaCount = currentCount - prevCount;
    prevCount = currentCount;

    rpm = ((float)deltaCount / COUNTS_PER_REV) / PID_DT_Motor * 60.0f;

    rpm = fabsf(rpm);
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

    ledcWrite(DCMOTOR, output_Motor);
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

    if (active)
    {
        ledcWrite(Fans, fanDuty);
    }
    else
    {
        ledcWrite(Fans, 0);
    }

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

    if (stepperFeed != nullptr)
    {
        if (active && rpm > 0.0f)
        {
            const float speedHz =
                extruderRPMToHz(rpm);

            stepperFeed->setSpeedInHz(speedHz);
            stepperFeed->runBackward(); // extruder direction reversed (was runForward)
        }
        else
        {
            stepperFeed->stopMove();
        }
    }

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