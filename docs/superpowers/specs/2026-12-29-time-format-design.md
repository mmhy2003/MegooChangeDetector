# Time format: design

Date: 29 December 2026. Size: a small change. Approved by the product owner.

## Why
The product owner wants to choose between 24 hours and AM/PM in Settings, below the time zone. We take it to be so that times read
the way they're used to. (That's our reading. They didn't object to it.)

## What it does
- Settings, General: a dropdown **Time format** between "Time zone" and "Keep pictures for", with "24 hours (16:30)" and
  "AM/PM (4:30 PM)". It saves as soon as it's chosen, like its neighbours.
- The default is 24 hours, also for installations that exist already.
- It belongs to the account, so it applies on all devices.
- It applies to every time that the app writes: cards, changes, problems, logins, steps, the last alert of a device, the last and the
  next check, and the hours in "Checks every hour, from 8:00 AM to 6:00 PM".
- AM/PM is written "4:30 PM", without a zero in front. Midnight is "12:00 AM", noon "12:00 PM".

## Goals
- No time is left in the old format, and none is broken across two lines.
- Everything still fits at 280 pixels, also with large text. AM/PM is the longer one.

## Not part of this
- The fields **From** and **Until** under "More options". They're the browser's own and follow the device's language.
- Other ways to write dates, and asking for the format at setup.
- Alerts. There are no times in them.

## Approaches
1. **With the account, like the time zone (chosen).** Set once for all devices, and the server writes the right times at once.
2. On each device. It would have to be set again on every phone and computer.
3. From the browser's language. Nothing to choose, and it can guess wrong.

## Left to the builder
How it's stored, and how it gets to where times are written.
