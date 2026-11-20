FROM python:3.13-alpine
RUN pip3 install --no-cache-dir 'requests==2.34.2' && adduser -S -H app
WORKDIR /app
COPY fuelprices-bot.py .
USER app
CMD ["python3", "-u", "fuelprices-bot.py"]
