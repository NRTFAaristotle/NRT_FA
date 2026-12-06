from netCDF4 import Dataset
import datetime as dt
from dateutil.relativedelta import relativedelta
import time
import matplotlib.pyplot as plt
import matplotlib.colors as colors
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
import pandas as pd
import numpy as np
import xarray as xr
from tqdm import tqdm
from pathlib import Path
import os
from matplotlib.lines import Line2D

import warnings
from tqdm import TqdmWarning
warnings.filterwarnings("ignore", category=TqdmWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="pydap")

def coordinate_point(LatLonBox):
    while True:
        try:
            Lat = float(input("Enter your Latitude: ").strip())
        except ValueError:
            print("Invalid coordinates. Please enter numerical values.")
            continue
        if not LatLonBox[0] <= Lat <= LatLonBox[1]:
            print(f"Latitude out of bounds. Allowed range: {LatLonBox[0]} to {LatLonBox[1]}.")
            continue
        Lat = round(Lat, 2)
        break
    while True: 
        try: 
            Lon = float(input("Enter your Longitude: ").strip())
        except ValueError:
            print("Invalid coordinates. Please enter numerical values.")
            continue
        if not LatLonBox[2] <= Lon <= LatLonBox[3]:
            print(f"Longitude out of bounds. Allowed range: {LatLonBox[2]} to {LatLonBox[3]}.")
            continue
        Lon = round(Lon, 2)
        break
    print("\nCoordinates:")
    print(f"Latitude: {Lat}")
    print(f"Longitude: {Lon}\n")
    return Lat, Lon

def define_indices():
    available_indices = ['FWI', 'ISI', 'FFMC', 'DC', 'DMC', 'BUI', 'DSR']
    while True:
        index_input = input("Select indices separated by commas (e.g. FWI,ISI,DC) or type 'all': ").strip()
        if not index_input:
            print("No index selected. Please enter at least one valid index or 'all'.\n")
            continue
        if index_input.lower() == "all":
            Ncvarsload = available_indices.copy()
            break
        Ncvarsload = []
        for index in index_input.split(","):
            index = index.strip()
            index = index.upper()
            if index:
                Ncvarsload.append(index)
        Ncvarsload = list(dict.fromkeys(Ncvarsload))
        invalid_indices = [index for index in Ncvarsload if index not in available_indices]
        if invalid_indices:
            print(f"Invalid indices: {invalid_indices}")
            print(f"Available indices: {available_indices}")
            print("Please try again.\n")
            continue
        break
    print("Selected indices:", Ncvarsload)
    return Ncvarsload

def last_available_frmv3():
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    if now.hour < 12: # daily product at 12h Portugal (11/12h UTC in summer/winter)
        now -= dt.timedelta(days=1)
    return now.replace(hour=12,minute=0,second=0,microsecond=0)

def add_logos(fig, logo_ipma=None, logo_lsa=None, ipma_position=(0.43, 0.045), lsa_position=(0.53, 0.045), ipma_zoom=0.13, lsa_zoom=0.07):
    for logo, position, zoom in ((logo_ipma, ipma_position, ipma_zoom), (logo_lsa, lsa_position, lsa_zoom)):
        if logo is not None:
            if isinstance(logo, (str, os.PathLike)):
                logo = plt.imread(logo)
            image = OffsetImage(logo, zoom=zoom)
            annotation = AnnotationBbox(image, position, xycoords="figure fraction", frameon=False, box_alignment=(0.5, 0.5))
            fig.add_artist(annotation)
            # fig.add_artist(AnnotationBbox(OffsetImage(logo, zoom=zoom), position, xycoords="figure fraction", frameon=False))

# #load values from lsa saf thredds
class lsa_product:
    """
    Class to describe products
    Full file URL to be generated as:
    https://{user}:{passwd}@{server_url}/{product_path}/YYYY/MM/DD/{product_fname}_SLOT.nc
    """
    
    def __init__(self,product_path,product_fname,server_url="thredds.lsasvcs.ipma.pt/thredds/dodsC"):
        """
        Initialize product details:
        product_path: path of product in thredds server eg. /MSG/MTFVC/NETCDF/ p
        prouct_fname: file name of products, excluding slot, eg. NETCDF4_LSASAF_MSG_FVC-D10_MSG-Disk
        server_url: server URL
        """
        self.path=product_path
        self.fname=product_fname
        self.server=server_url
        self.user=None
        self.passwd=None
    
    def file_url(self,slot):
        """
        Function to generate and return file URL
        Inputs:
        slot: slot in datetime format
        Return:
        file_url: file URL
        """
        return f"{self.path}{slot.strftime('%Y/%m/%d/')}{self.fname}_{slot.strftime('%Y%m%d%H%M')}.nc"
        
    def full_url(self,file_url,check=False):
        
        """
        Function to generate and return full file URL
        Inputs:
        file url: slot in datetime format
        check: if True, tries to open the file
        Return:
        file_url: full file URL. 
                  If check is True and file can be opened, returns full file URL
                  If check is True and file cannot be opened, return None
        """
        if self.server is None:
            full_url = file_url
        else:
            full_url = f"https://{self.user}:{self.passwd}@{self.server}/{file_url}"
        
        if check:
            try:
                # try to open file 
                nc = Dataset(full_url,'r')
                nc.close()
            except:
                print("Could not open file:",file_url)
                full_url = None
        return full_url 

# list of slots to be processed:
def gen_slot_list(dstart,dend,product_freq):
    """
    Function to generate a list of slots
    """
    if product_freq == "day15":
        # special case for products on day 15
        dlist = [ dt.datetime(dd.year,dd.month,15) for dd in pd.date_range(dstart,dend,freq='M') ]
    else:
        dlist = pd.date_range(dstart,dend,freq=product_freq)
    return dlist 

# Load data 
def load_product_slots_domain(product,slot_list,Ncvarsload,LatLonBox=None,LatLonPoint=None):
    """
    Function to load time series of a given product for a given domain"
    Inputs:
    
    Returns:
    
    """
    Box=False
    Point=False
    if LatLonBox is not None and LatLonPoint is None:
        # List with Lon/Lat slices to be used by xarray to cut domain
        Box=True
        if "MSG" in product.path or "MSG-IODC" in product.path:
            LatLonSlice = [ slice(LatLonBox[1],LatLonBox[0]), ## swapped for MSG
                            slice(LatLonBox[2],LatLonBox[3])] 
        else:
            LatLonSlice = [ slice(LatLonBox[0],LatLonBox[1]),
                            slice(LatLonBox[2],LatLonBox[3])] 
    
    if LatLonBox is None and LatLonPoint is not None:
        Point=True
    
    if not Box and not Point:
        print("Must provide LatLonBox or LatLonPoint")
        return None
    tstart=time.time()
    ds_tmp=[] # temporary list to store datasets before concatenation
    slots_miss=[] # list to store missing files
    pbar = tqdm(
    slot_list,
    desc="Loading files",
    unit="file",
    leave=True
    )
    for slot in pbar:
        furl = product.full_url(product.file_url(slot))

        # try to open with xarray as dataset
        try:
            
            ds = xr.open_dataset(furl, engine="pydap")

            if "x" in ds.coords and "y" in ds.coords:
                ds = ds.rename({
                    "x": "lon",
                    "y": "lat"
                })
            
            analysis_time = ds.time.values[0]
            ds = ds.isel(time=slice(0,1))
            ds = ds.assign_coords(time=[analysis_time])

        except Exception:
            slots_miss.append(slot)
            
            if slot == slot_list[-1]:
                print(
                    f"\nWARNING: The most recent requested file "
                    f"({slot:%Y-%m-%d %H:%M}) could not be loaded."
                )
                print(
                    "The file may not yet be available, or there may "
                    "be a connection, URL, or data access issue."
                )

            continue
        
        # cut domain and select variables 
        try:
            xtmp = ds.sel(
                lat=LatLonSlice[0],
                lon=LatLonSlice[1]
            )[Ncvarsload]

            xtmp.load()
            ds_tmp.append(xtmp)

        except Exception as e:
            import traceback

            traceback.print_exc()
            print(f"Check: https://{product.server}/{product.file_url(slot)}.html")

        # pbar.set_description("Processing %s" % slot) # update progress bar 
    pbar.close()
    # We're done, now concatenate datasets in time dimension
    if len(ds_tmp) > 0 :
        ds_full=xr.concat(ds_tmp,dim='time')
        print("\n----------------")
        print("Dataset summary")
        print(f"Loaded {len(ds_tmp)} files.")
        print(f"Period: {slot_list[0]:%Y-%m-%d} → {slot_list[-1]:%Y-%m-%d}")
        print(f"Missing files: {len(slots_miss)}")
        if slots_miss:
            print(slots_miss)
        print(f"Variables : {list(ds_full.data_vars)}")
        print(f"Dimensions: {dict(ds_full.sizes)}")
        print(f"Latitude  : {ds_full.lat.min().values:.2f} to {ds_full.lat.max().values:.2f}")
        print(f"Longitude : {ds_full.lon.min().values:.2f} to {ds_full.lon.max().values:.2f}")
        return ds_full
    else:
        print(f"Could not load any slot !")
        print(f"Check: https://thredds.lsasvcs.ipma.pt/thredds/")
        print(f"First: {product.file_url(slot_list[0])}")
        print(f"Last: {product.file_url(slot_list[-1])}")
        return None

INDEX_CLASSES = {
    "FWI": {
        "thresholds": [0, 11.2, 21.3, 38, 50, 70],
        "ylabel": "Fire Weather Index (FWI)"
    },
    "ISI": {
        "thresholds": [0, 3.2, 5, 7.5, 13.4, 26.8],
        "ylabel": "Initial Spread Index (ISI)"
    },
    "FFMC": {
        "thresholds": [0, 82.7, 86.1, 89.2, 93, 96],
        "ylabel": "Fine Fuel Moisture Code (FFMC)"
    },
    "DC": {
        "thresholds": [0, 256.1, 334.1, 450.6, 600, 749.4],
        "ylabel": "Drought Code (DC)"
    },
    "DMC": {
        "thresholds": [0, 15.7, 27.9, 53.1, 83.6, 160.7],
        "ylabel": "Duff Moisture Code (DMC)"
    },
    "BUI": {
        "thresholds": [0, 24.2, 40.7, 73.3, 133.1, 193.1],
        "ylabel": "Build Up Index (BUI)"
    },
    "DSR": {
        "thresholds": [0, 2, 6.1, 17, 27.7, 50.2],
        "ylabel": "Daily Severity Rating (DSR)"
    },
}
CLASS_LABELS = ["Low","Moderate","High","Very High","Extreme","Very Extreme"]
CLASS_COLORS = ["lightgreen","yellow","orange","chocolate","firebrick","maroon"]
cmap = colors.ListedColormap(["lightgreen","yellow","orange","chocolate","firebrick","maroon"])

def plot_fire_index(
    ds,
    variable,
    latitude,
    longitude,
    index_classes=INDEX_CLASSES,
    time_index=-1,
    ax=None
):
    if variable not in index_classes:
        raise ValueError(f"Index '{variable}' not defined in INDEX_CLASSES.\nAvailable Indices: {list(index_classes.keys())}")

    plot_config = index_classes[variable]
    thresholds = plot_config["thresholds"]
    bounds = thresholds + [thresholds[-1] * 10]
    norm = colors.BoundaryNorm(bounds,cmap.N,clip=True)
    if isinstance(ds, xr.Dataset):
        data = ds[variable]
    else:
        data = ds
    if "time" in data.dims:
        data_day = data.isel(time=time_index)
        date_str = pd.to_datetime(data_day["time"].values).strftime("%d/%m/%Y")
    else:
        data_day = data
        date_str = ""

    if ax is None:
        fig, ax = plt.subplots(figsize=(8, 6))
    else:
        fig = ax.figure
    im = data_day.plot(ax=ax,cmap=cmap,norm=norm)
    im.axes.set_title(f"{variable} - {date_str}")
    cbar = im.colorbar
    cbar.set_ticks(thresholds)
    ylabel = plot_config.get("ylabel", variable)
    cbar.set_label(ylabel)
    if latitude is not None and longitude is not None:
        ax.scatter(
            longitude,
            latitude,
            marker="x",
            color="black",
            label=f"Lat={latitude}, Lon={longitude}"
            )
        ax.legend(loc="upper left")
        ax.set_ylabel("Latitude")
        ax.set_xlabel("Longitude")
    return fig, ax

def plot_index_evo(
        ds_full,
        variable,
        latitude,
        longitude,
        ds_percentiles=None,
        ax=None,
        time_index=-1,
        fire_name=None,
        output_folder="output"
        ):
    if variable not in INDEX_CLASSES:
        raise ValueError(
            f"Index '{variable}' not defined in INDEX_CLASSES."
            f"Available Indices: {list(INDEX_CLASSES.keys())}"
        )
    class NoPercentilesError(Exception):
        pass
    plot_config = INDEX_CLASSES[variable]
    thresholds = plot_config["thresholds"]
    ylabel = plot_config.get("ylabel", variable)

    end_date = pd.Timestamp(ds_full["time"].isel(time=time_index).values)
    start_date = end_date - relativedelta(months=2)
    ds_date = ds_full.sel(time=slice(start_date, end_date))
    date_i = pd.to_datetime(ds_full["time"].isel(time=time_index).values).strftime("%d/%m/%Y")

    lat = ds_date["lat"].values
    lon = ds_date["lon"].values

    iy = np.argmin(np.abs(lat - latitude))
    ix = np.argmin(np.abs(lon - longitude))

    lat_real = lat[iy]
    lon_real = lon[ix]

    values = ds_date[variable][:, iy, ix].values
    dates = ds_date["time"].values

    p95_values = None
    p99_values = None
    if ds_percentiles is not None:
        available_indices = [str(i).strip() for i in ds_percentiles["index"].values]
        if variable not in available_indices:
            raise ValueError(f"Index '{variable}' has no defined percentiles."
                f"Available Indices percentiles: {available_indices}")

        lat_p = ds_percentiles["lat"].values
        lon_p = ds_percentiles["lon"].values

        iy_p = np.argmin(np.abs(lat_p - latitude))
        ix_p = np.argmin(np.abs(lon_p - longitude))

        percentile_months = ds_percentiles["month"].values
        percentile_days = ds_percentiles["day"].values

        month_day_lookup = {
            (int(month), int(day)): i
            for i, (month, day) in enumerate(zip(percentile_months, percentile_days))
        }
        percentile_indices = []
        for date in dates:
            timestamp = pd.Timestamp(date)
            key = (timestamp.month, timestamp.day)
            if key not in month_day_lookup:
                raise ValueError(f"No percentiles available on this date: {timestamp.strftime('%Y-%m-%d')}")
            percentile_indices.append(month_day_lookup[key])

        percentile_indices = np.asarray(percentile_indices, dtype=int)

        p95_calendar = (ds_percentiles["P95"].sel(index=variable).values)
        p99_calendar = (ds_percentiles["P99"].sel(index=variable).values)

        p95_values = p95_calendar[percentile_indices, iy_p, ix_p]
        p99_values = p99_calendar[percentile_indices, iy_p, ix_p]
    
    if (
    not np.any(np.isfinite(p95_values))
    or not np.any(np.isfinite(p99_values))
    ):
        raise NoPercentilesError("No percentiles available for these coordinates.\n"
        "Check if latitude and longitude are within bounds "
        "and don't correspond to water."
        )
    #Defining ymin and ymax
    candidates = [np.nanmax(values) if np.any(np.isfinite(values)) else 0,max(thresholds) if len(thresholds) else 0]
    if p95_values is not None:
        if np.any(np.isfinite(p95_values)):
            candidates.append(np.nanmax(p95_values))
        if np.any(np.isfinite(p99_values)):
            candidates.append(np.nanmax(p99_values))
    
    ymax = max(candidates) * 1.05
    if ymax <= 0:
        ymax = 1
    if variable == 'FFMC':
        ymin = np.nanmin(values)*0.95
    else: 
        ymin = 0
    print(f"\nIndex: {variable} - {start_date.strftime('%Y/%m/%d')} ->  {end_date.strftime('%Y/%m/%d')}"
)

    if ax is None:
        fig, ax = plt.subplots(figsize=(10, 5))
    else:
        fig = ax.figure

    ax.plot(
        dates, values,
        color="black",
        linewidth=2,
        label=variable,
        zorder=5
    )
    if p95_values is not None:
        ax.plot(
            dates, p95_values,
            color="teal",
            linewidth=1.8,
            linestyle="--",
            label="P95",
            zorder=6
        )
    if p99_values is not None:
        ax.plot(
            dates, p99_values,
            color="midnightblue",
            linewidth=1.8,
            linestyle="--",
            label="P99",
            zorder=7
        )
    bounds = list(thresholds) + [ymax]
    for i in range(len(bounds) - 1):
        lower = bounds[i]
        upper = bounds[i + 1]
        if upper > lower:
            ax.axhspan(
                lower,
                upper,
                color=CLASS_COLORS[i],
                alpha=0.4,
                zorder=0
            )
    ax.set_title(f"{variable} Evolution - {date_i}")
    ax.set_xlabel("Date")
    ax.set_ylabel(ylabel)
    ax.set_ylim(ymin, ymax)
    ax.grid(True, alpha=0.3)
    tick_dates = pd.date_range(start=start_date,end=end_date,periods=6)
    ax.set_xlim(start_date, end_date)
    ax.set_xticks(tick_dates)
    ax.set_xticklabels([date.strftime("%d/%m/%Y") for date in tick_dates],fontsize=9)
    ax.margins(x=0)
    handles, labels = ax.get_legend_handles_labels()
    handles.append(Line2D([], [], linestyle="none",label=f"Lat: {lat_real:.2f}° | Lon: {lon_real:.2f}°"))
    ax.legend(handles=handles,loc="upper center",bbox_to_anchor=(0.5, -0.20),ncol=4,frameon=True,fontsize=8,columnspacing=0.5,handlelength=2,handletextpad=0.5,borderaxespad=0)
    return fig, ax

def plot_combined_index(
    ds_full,
    variable,
    latitude,
    longitude,
    fire_name,
    ds_percentiles=None,
    time_index=-1,
    output_folder="output",
    date=None,
    logo_ipma=None,
    logo_lsa=None
):
    fig, axes = plt.subplots(
        1, 2,
        figsize=(15, 5.2),
        gridspec_kw={"width_ratios": [1.2, 1]}
    )
    add_logos(fig, logo_ipma, logo_lsa, ipma_position=(0.44, 0.045), lsa_position=(0.54, 0.045), ipma_zoom=0.13, lsa_zoom=0.05)

    plot_fire_index(
        ds_full,
        variable=variable,
        latitude=latitude,
        longitude=longitude,
        time_index=time_index,
        ax=axes[0]
    )
    plot_index_evo(
        ds_full,
        variable=variable,
        latitude=latitude,
        longitude=longitude,
        ds_percentiles=ds_percentiles,
        time_index=time_index,
        ax=axes[1],
        fire_name=fire_name,
        output_folder=output_folder
    )
    date = pd.to_datetime(ds_full["time"].isel(time=time_index).values).strftime("%Y%m%d")
    fig.suptitle(f"{variable} - Spatial and Temporal analysis",fontsize=15)
    fig.subplots_adjust(left=0.06,right=0.94,top=0.84,bottom=0.2,wspace=0.12)
    output_folder = Path(output_folder)
    index_plots_dir = output_folder / "fire_indices" / "fire_plots"
    index_plots_dir.mkdir(parents=True, exist_ok=True)
    plot_name = f"{fire_name}_{variable}_analysis_{date}.png"
    plot_path = index_plots_dir / plot_name
    fig.savefig(plot_path, dpi=300, bbox_inches="tight")
    print(f"{variable} Figure saved in: {index_plots_dir}")
    return fig, axes
    
def export_index_stats(
    ds_full,
    indices,
    latitude,
    longitude,
    start_date,
    end_date,
    output_folder,
    fire_name
):

    if ds_full is None or ds_full.sizes.get("time", 0) == 0:
        raise ValueError("No FRMv3 data available for statistics.")

    iy = np.abs(ds_full["lat"].values - latitude).argmin()
    ix = np.abs(ds_full["lon"].values - longitude).argmin()

    lat_real = float(ds_full["lat"].values[iy])
    lon_real = float(ds_full["lon"].values[ix])

    ds_period = ds_full.sel(time=slice(pd.Timestamp(start_date),pd.Timestamp(end_date)))

    if ds_period.sizes.get("time", 0) == 0:
        raise ValueError("No data available within the selected period.")

    results = []

    print("\nFire danger class statistics:")
    print(f"Period: {start_date} → {end_date}")
    print(f"Location: {lat_real:.2f}°N, {lon_real:.2f}°E")

    for variable in indices:

        thresholds = INDEX_CLASSES[variable]["thresholds"]
        values = ds_period[variable][:, iy, ix].values
        values = values[np.isfinite(values)]
        class_days = {}

        for i, name in enumerate(CLASS_LABELS):
            lower = thresholds[i]
            if i < len(thresholds) - 1:
                upper = thresholds[i + 1]
                days = np.sum((values >= lower) & (values < upper))
            else:
                days = np.sum(values >= lower)
            class_days[name] = int(days)

        results.append({"Index": variable,**class_days})
        print(f"\n{variable}:")
        for name, days in class_days.items():
            print(f"  {name:15s}: {days:3d} days")

    if not results:
        raise ValueError("No valid index statistics could be calculated.")

    output_folder = Path(output_folder)
    output_folder.mkdir(parents=True, exist_ok=True)
    output_file = output_folder / "fire_indices" / f"{fire_name}_Index_stats.csv"
    df_stats = pd.DataFrame(results)
    with open(output_file, "w", encoding="utf-8-sig", newline="") as f:
        title = (f"Days in each class - "f"{pd.Timestamp(start_date).strftime('%Y-%m-%d')} - "f"{pd.Timestamp(end_date).strftime('%Y-%m-%d')}")
        f.write(title + f"\nLat = {latitude}, Lon = {longitude}")
    df_stats.to_csv(output_file,index=False,encoding="utf-8-sig")
    print(f"\nIndex Statistics saved in: {output_file}")
    return df_stats


# %%
