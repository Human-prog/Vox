Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SetOutputToWaveFile("C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Project Vox/benchmarks/datasets/reference_tts.wav")
$s.Speak("Experience is not what happens to a man. It is what a man does with what happens to him.")
$s.Dispose()
