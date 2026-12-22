*** Settings ***
Documentation     Noise injection: communication degrades gracefully, never silently.
...               Thresholds come from the minimum measured over 20 random seeds, minus a margin.
Library           resources/PlcBench.py
Test Setup        Set Up Grid Of Meters    count=50    spacing_m=40
Test Tags         noise

*** Test Cases ***
Success Rate Under Increasing Noise
    [Template]    Under Noise Success Rate Should Be At Least
    # noise (dB)    minimum success (%)
    0               100
    10              95
    15              93
    18              70

Every Meter Is Accounted For Even Under Heavy Noise
    [Template]    Under Noise No Meter Should Vanish
    20
    25
    30

Damaged Frames Are Rejected, Never Stored
    Inject Noise    18
    FOR    ${i}    IN RANGE    10
        Run Collection Campaign
    END
    Stored Readings Should All Be Intact
    Stored Index Should Never Decrease

Noise Near One Meter Does Not Cut The Rest Of The Grid
    Inject Local Noise    M005    25
    Run Collection Campaign
    Success Rate Should Be At Least    95

Collection Under 15 dB Of Noise Still Fits The Time Budget
    [Tags]    performance
    Inject Noise    15
    Run Collection Campaign
    Campaign Should Take Less Than    30

*** Keywords ***
Under Noise Success Rate Should Be At Least
    [Arguments]    ${noise_db}    ${minimum}
    Set Up Grid Of Meters    count=50    spacing_m=40
    Inject Noise    ${noise_db}
    Run Collection Campaign
    Success Rate Should Be At Least    ${minimum}
    Every Meter Should Be Accounted For

Under Noise No Meter Should Vanish
    [Arguments]    ${noise_db}
    Set Up Grid Of Meters    count=50    spacing_m=40
    Inject Noise    ${noise_db}
    Run Collection Campaign
    Every Meter Should Be Accounted For
