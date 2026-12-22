*** Settings ***
Documentation     Data integrity at the concentrator: what reaches billing must be intact and plausible.
Library           resources/PlcBench.py
Test Setup        Run Keywords    Set Up Grid Of Meters    count=10    spacing_m=40    AND    Run Collection Campaign
Test Tags         integrity

*** Test Cases ***
A Frame With A Flipped Bit Is Rejected By The CRC
    ${accepted}=    Offer Corrupted Reading    M003
    Should Not Be True    ${accepted}

An Energy Index That Goes Down Is Refused And Flagged
    ${accepted}=    Offer Reading With Lower Index    M004
    Should Not Be True    ${accepted}
    Anomalies Should Mention    M004: index went down

A Reading Received Twice Is Stored Once
    [Documentation]    A retry can deliver the same frame twice: billing must not count it twice.
    ${before}=      Stored Reading Count    M002
    ${accepted}=    Offer Last Reading Again    M002
    Should Be True    ${accepted}    msg=A duplicate is not an error: it is acknowledged
    ${after}=       Stored Reading Count    M002
    Should Be Equal As Integers    ${after}    ${before}
