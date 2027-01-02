import sounddevice as sd
import numpy as np
import time

# --- Configuration ---
# Set these to match your hardware setup
#Try to use low latency devices - avoid bluetooth devices.
INPUT_DEVICE_INDEX = 2  
OUTPUT_DEVICE_INDEX = 1 

# If you are using a dedicated audio interface (such as a Scarlett 2i2), then the sample rate below MUST match the sample rate set in it.
# 44100 is the standard and most compatible rate.
SAMPLE_RATE = 44100

# --- Performance & Stability Parameters ---
BLOCK_SIZE = 2048       # A balanced block size for good performance
LATENCY = 'low'        
# --- Adaptive Filter Parameters (Tunable) ---
FILTER_LENGTH = 512
# How fast the filter learns, as a fraction of the largest stable step (keep it between 0 and 1).
# It is scaled by the loudness of the input, so the same value works for quiet and loud noise.
STEP_SIZE = 0.5

# --- Safety ---
# Hard ceiling on the anti-noise sent to the speaker (1.0 = full scale).
# The filter can go unstable and produce samples far beyond full scale, which hits
# the speaker (and your ears) at maximum volume. Raise this only once things are stable.
OUTPUT_LIMIT = 0.25

# --- Global State ---
w = np.zeros(FILTER_LENGTH)     # w[0] weighs the newest sample
history = np.zeros(0)           # recent microphone samples, oldest first
delay = None                    # samples between recording a sound and the speaker answering it

def as_frames(samples, count):
    """The last `count` windows of FILTER_LENGTH samples, each with its newest sample first."""
    windows = np.lib.stride_tricks.sliding_window_view(samples, FILTER_LENGTH)
    return windows[-count:, ::-1]

def stable_lms_callback(indata, outdata, frames, time_info, status):
    """
    This callback uses the efficient Block LMS algorithm for stable performance.

    Whatever is sent out now is only heard `delay` samples after the newest sample was
    recorded. So the filter learns to predict the noise that far ahead: steady sounds (hum,
    fans) can be predicted, random sounds (hiss, speech) cannot.
    """
    global w, history, delay

    if status:
        print(status)

    if delay is None:
        # The sound card reports when the block was recorded and when the answer will be played
        round_trip = time_info.outputBufferDacTime - time_info.inputBufferAdcTime if time_info else 0
        delay = max(frames, int(round(round_trip * SAMPLE_RATE)))
        history = np.zeros(FILTER_LENGTH + delay + frames)

    d_block = indata[:, 0].astype(float)
    history = np.concatenate((history[frames:], d_block))

    # 1. What the filter would have predicted for this block, from sound `delay` samples older
    x_frames = as_frames(history[:-delay], frames)
    e = d_block - x_frames @ w

    # 2. Update the filter weights using the Block LMS algorithm, normalised by the input power
    power = np.sum(x_frames ** 2)
    if power > 1e-6 * frames:
        w += STEP_SIZE * (x_frames.T @ e) / power

    # 3. Predict the noise at the moment this output is heard, and send its opposite,
    #    hard-limited for speaker/hearing safety
    y = as_frames(history, frames) @ w
    out = np.clip(-y, -OUTPUT_LIMIT, OUTPUT_LIMIT)
    outdata[:] = out.reshape(-1, 1)


def main():
    """
    Sets up and starts the stable single-microphone audio stream.
    """
    print("--- Starting Stable ANC Prototype ---")
    print("Using efficient Block LMS algorithm.")
    
    try:
        print(f"Input Device: {sd.query_devices(INPUT_DEVICE_INDEX)['name']}")
        print(f"Output Device: {sd.query_devices(OUTPUT_DEVICE_INDEX)['name']}")
        print(f"Sample Rate: {SAMPLE_RATE} Hz")
        print(f"Output limit: {OUTPUT_LIMIT:.2f} of full scale")
        print("Press Ctrl+C to stop.")

        with sd.Stream(
            device=(INPUT_DEVICE_INDEX, OUTPUT_DEVICE_INDEX),
            samplerate=SAMPLE_RATE,
            blocksize=BLOCK_SIZE,
            latency=LATENCY,
            channels=1,
            dtype=np.float32,
            callback=stable_lms_callback
        ):
            while True:
                time.sleep(0.1)

    except KeyboardInterrupt:
        print("\nStream stopped.")
    except Exception as e:
        print(f"An error occurred: {e}")

if __name__ == "__main__":
    main()
