*** Settings ***
Documentation     Nominal conditions: a clean grid, every meter is read on time.
Library           resources/PlcBench.py
Test Setup        Set Up Grid Of Meters    count=50    spacing_m=40
Test Tags         nominal    smoke

*** Test Cases ***
All Meters Are Collected On A Quiet Grid
    Run Collection Campaign
    Success Rate Should Be At Least    100
    Every Meter Should Be Accounted For

Collection Of 50 Meters Fits The Time Budget
    [Tags]    performance
    Run Collection Campaign
    Campaign Should Take Less Than    20

Readings Stay Consistent Over A Day Of Campaigns
    [Documentation]    96 campaigns = one every 15 minutes for 24 hours.
    FOR    ${i}    IN RANGE    96
        Run Collection Campaign
    END
    Stored Index Should Never Decrease
    Stored Readings Should All Be Intact
