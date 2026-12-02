# Security policy

## Scope

This repository contains documentation, diagrams and a synthetic demonstration (`examples/safety-patterns`). The demonstration uses only the Python standard library. It makes no network connections, a test enforces this, and it cannot place orders with any broker. The private JARVIS system is not published here.

## Reporting a problem

Email **hello@nemogrowth.com** with the subject line "jarvis-showcase security". Please include the file and line, what you observed, and how to reproduce it. Please do not open a public issue for anything that could expose personal or account information.

Reports are read by a person and acknowledged as soon as practical.

## What this repository should never contain

Credentials, API keys, tokens, account or order identifiers, balances, profit or loss figures, strategy parameters, risk-limit values, private URLs or local file paths. If you find any of these, please report it using the address above.
