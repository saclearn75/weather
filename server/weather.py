import openmeteo_requests
import requests_cache
from retry_requests import retry

import pandas as pd
import requests


from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from datetime import datetime, timedelta
import pytz

app = FastAPI()

# A list of allowed origins.
# For local development, you can allow all origins using ["*"]
origins = [
    "http://localhost",
    "http://127.0.0.1",
    "http://localhost:8080", # if you're serving the frontend on a different port
    "file://", # This is for when you open the file directly in the browser
    "null" # Some browsers, especially Safari, use "null" for file:// origins
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # For development, we'll allow all origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# You can define a data model for your request body for FastAPI
class DataPayload(BaseModel):
    latitude: float
    longitude: float
    req_date: str
    req_time: str

@app.post("/data")
def receive_data(payload: DataPayload):
    print(f"**** Received data: {payload}")
    # dp = DataPayload(latitude=+37.682032, longitude=-121.768379, req_date="2025-09-08", req_time="4 PM")
    array_of_temps=get_weather_from_site(payload)
    
    return array_of_temps #{"message": "Data received successfully!", "data": payload}


# url = "https://api.weather.gov/points/37.7005,-121.7615"  #  https://api.weather.gov/points/{latitude},{longitude}

@app.get("/")
def read_root():
    return {"Hello": "World. From WeatherAPI"}

def convert_date_time(start_date: str, start_time:str):
    # Re-creating the combined datetime object from the previous example

    date_object = datetime.strptime(start_date, "%Y-%m-%d").date()
    # time_object = datetime.strptime(time_str, "%I %p").time()
    # combined_datetime = datetime.combine(date_object, time_object)

    # Add a timedelta of 1 day to the combined datetime object
    end_date = date_object + timedelta(days=1)
    print (f'{str(date_object)}, {str(end_date)}')
    return str(date_object), str(end_date)

    # Format the new datetime object to an ISO 8601 string
    # end_date_string = end_date_time.isoformat()


def convert_naive_time_to_utc(my_date:str, mytime:str):

    # --- Step 1 & 2: Create a timezone-aware datetime object from your strings ---
    # Combine your date and time into a naive datetime object.
    # The `date.combine` method is a clean way to do this.
    naive_datetime = datetime.combine(
        datetime.strptime(my_date, '%Y-%m-%d').date(),
        datetime.strptime(mytime, '%I %p').time()
    )

    # Assume your local time is 'America/Los_Angeles'
    local_tz = pytz.timezone('America/Los_Angeles')
    aware_datetime = local_tz.localize(naive_datetime)

    # Convert your local time to UTC to match the DataFrame's timezone
    utc_datetime = aware_datetime.astimezone(pytz.utc)
    # print (f'convert-func: {my_date=} {mytime=}, {str(utc_datetime)=}')
    return utc_datetime


def get_temperatures_for_time (date: str, mytime:str, data: pd.DataFrame):

    dt_utc = convert_naive_time_to_utc(date, mytime)
    list_of_temps = []
    for _ in range(3):
        dt_utc += timedelta(hours=1)
        # print (f'get_temperatures_for_time: {date=}, {mytime=}, utc{str(dt_utc)} temp {data[ data["date"]==dt_utc ]["Temperature_Fahrenheit"].iloc[0]}')  
        list_of_temps.append(float(data[ data["date"]==dt_utc ]["Temperature_Fahrenheit"].iloc[0]))
    
    return list_of_temps
    #     print(f'\t\t Temperature on {str(date_object)} at {str(time_object)} is {df[df[]]}')
    #     temps.append()



def get_weather_from_site(payload:DataPayload):


    # Setup the Open-Meteo API client with cache and retry on error
    cache_session = requests_cache.CachedSession('.cache', expire_after = 3600)
    retry_session = retry(cache_session, retries = 5, backoff_factor = 0.2)
    openmeteo = openmeteo_requests.Client(session = retry_session)

    T_starttime_endtime = convert_date_time(payload.req_date, payload.req_time)
    # print(f'{T_starttime_endtime[0], T_starttime_endtime[1]}')


    # Make sure all required weather variables are listed here
    # The order of variables in hourly or daily is important to assign them correctly below
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": payload.latitude,    #locations["home"]['lat'],        #52.52,
        "longitude": payload.longitude,  #locations["home"]['long'],        #13.41,
        "hourly": "temperature_2m",
        "timezone": "auto",
        "start_date": T_starttime_endtime[0],          #"2025-09-02",
        "end_date": T_starttime_endtime[1],            #"2025-09-05",
    }
    
    responses = openmeteo.weather_api(url, params=params)

    # Process first location. Add a for-loop for multiple locations or weather models
    response = responses[0]
    print(f"Coordinates: {response.Latitude()}°N {response.Longitude()}°E")
    print('\n')# print(f"Elevation: {response.Elevation()} m asl")
    print(f"Timezone: {response.Timezone()}{response.TimezoneAbbreviation()}")
    print(f"Timezone difference to GMT+0: {response.UtcOffsetSeconds()}s")
    print(2*'\n')
    # Process hourly data. The order of variables needs to be the same as requested.
    hourly = response.Hourly()
    print ('-----\n hourly\n-----')
    print(hourly)
    hourly_temperature_2m = hourly.Variables(0).ValuesAsNumpy()

    hourly_data = {"date": pd.date_range(
        start = pd.to_datetime(hourly.Time(), unit = "s", utc = True),
        end = pd.to_datetime(hourly.TimeEnd(), unit = "s", utc = True),
        freq = pd.Timedelta(seconds = hourly.Interval()),
        inclusive = "left"
    )}
    # print(f'\n\n {hourly.Time()=}, {hourly.TimeEnd()=}, {hourly.Interval()=}')
    print(f'\n\n    {pd.to_datetime(hourly.Time(), unit = "s", utc = True)=}, \n \
                    {pd.to_datetime(hourly.TimeEnd (), unit = "s", utc = True)=}\n')

    print(f'\n\n{len(hourly_data["date"])=}')

    hourly_data["Temperature_Celcius"] = hourly_temperature_2m
    hourly_data["Temperature_Fahrenheit"] = (hourly_data["Temperature_Celcius"] * 9/5) + 32

    hourly_dataframe = pd.DataFrame(data = hourly_data)
    print("\nHourly data\n", hourly_dataframe.head(5))

    array_of_temps = get_temperatures_for_time(date=T_starttime_endtime[0], mytime=payload.req_time,data=hourly_dataframe)
    print (f'{array_of_temps=}')
    return array_of_temps #{'msg':'data is printed'}


if __name__ == "__main__":
    def main():
        dp = DataPayload(latitude=+37.682032, longitude=-121.768379, req_date="2025-09-08", req_time="4 PM")
        get_weather_from_site(dp)

    main()
