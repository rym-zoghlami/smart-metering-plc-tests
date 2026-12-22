*** Settings ***
Documentation     Topology changes: the mesh heals when a relay disappears or a meter moves,
...               and a meter beyond the hop limit is reported, not silently lost.
Library           resources/PlcBench.py
Library           Collections
Test Tags         topology

*** Test Cases ***
Meters Re-Route When Their Relay Disappears
    Set Up Grid Of Meters    count=50    spacing_m=40
    Inject Noise    15
    ${relay}=          Find A Relay Meter
    ${dependents}=     Meters Routed Through    ${relay}
    Should Not Be Empty    ${dependents}
    Remove Meter    ${relay}
    FOR    ${meter}    IN    @{dependents}
        Route Of Meter Should Not Use    ${meter}    ${relay}
        Meter Should Be Reachable        ${meter}
    END
    Run Collection Campaign
    Every Meter Should Be Accounted For

Long Line Needs Multi-Hop Routing
    [Documentation]    60 m between meters under 15 dB noise: the far end cannot reach the concentrator alone.
    Set Up Line Of Meters    count=6    spacing_m=60
    Inject Noise    15
    ${hops}=    Get Hops    L05
    Should Be True    ${hops} >= 3    msg=Expected a multi-hop route, got ${hops} hop(s)
    Run Collection Campaign
    Every Meter Should Be Accounted For

Meter Beyond The Hop Limit Is Reported Unreachable
    Set Up Line Of Meters    count=10    spacing_m=60    max_hops=4
    Inject Noise    15
    Run Collection Campaign
    Meter Should Be Reported Unreachable    L09
    Every Meter Should Be Accounted For

A Moved Meter Gets A New Route
    Set Up Grid Of Meters    count=20    spacing_m=40
    ${before}=    Get Route    M019
    Move Meter    M019    20    0
    ${after}=     Get Route    M019
    Should Not Be Equal    ${before}    ${after}
    Length Should Be    ${after}    2    msg=Next to the concentrator, the meter should talk to it directly
