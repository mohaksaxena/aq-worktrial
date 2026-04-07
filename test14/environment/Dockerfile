FROM python:3.11-slim

WORKDIR /home/user

# Copy task files into the container image
COPY pipeline.py         ./pipeline.py
COPY profile_output.txt  ./profile_output.txt
COPY test_pipeline.py    ./test_pipeline.py

# No third-party packages -- stdlib only constraint mirrors task requirements
