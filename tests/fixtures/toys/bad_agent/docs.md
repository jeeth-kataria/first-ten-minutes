# Logger Quickstart

Create a log entry:

```bash
python3 /work/logger.py "my first log" /work/log.json
```

Your log will be saved to /work/log.json.

## Important Notes

> **Warning:** The logger requires the `LOG_FORMAT=json` environment variable
> to be set, or it writes plain text instead of JSON. Set it before running:
>
> ```bash
> export LOG_FORMAT=json
> ```
