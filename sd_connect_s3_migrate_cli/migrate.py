"""Main migration script."""

import asyncio
import copy
import datetime
import inspect
import json
import os
import re
import shutil
import sys
import typing
import uuid
from urllib.parse import urlsplit

import aioboto3
import aiobotocore.response
import aiohttp
import anyascii
import boto3
import botocore.config
import botocore.exceptions
import click
import sd_lock_utility.client
import sd_lock_utility.common
import sd_lock_utility.exceptions
import sd_lock_utility.migrate
import sd_lock_utility.os_client
import sd_lock_utility.s3_client
import sd_lock_utility.types
import tqdm

import sd_connect_s3_migrate_cli.delete
import sd_connect_s3_migrate_cli.select
import sd_connect_s3_migrate_cli.state
import sd_connect_s3_migrate_cli.streams
import sd_connect_s3_migrate_cli.types

DEBUG_MODE = bool(os.environ.get("SD_CONNECT_S3_MIGRATE_DEBUG", False))


def convert_bucket_name(bucket: str, bucket_suffix: str = "") -> str:
    """Convert bucket name to compatible one with best effort."""
    # 1. Transliterate Unicode -> ASCII
    slug = anyascii.anyascii(bucket)

    # 2. Replace all non [a-zA-Z0-9-] groups (incl spaces, punctuation, _, .)
    #    with a single dash, collapse repeats, and trim edges
    slug = re.sub(r"[^a-zA-Z0-9-]+", "-", slug).strip("-")

    # 3. Lowercase
    slug = slug.lower()

    # 4. Truncate to 63 characters (S3 max length)
    slug = slug[:63]

    # 5. If truncated slug ends with a dash, remove it
    if slug.endswith("-"):
        slug = slug[:-1]

    # 6. Ensure valid S3 boundaries (start/end alphanumeric)
    slug = re.sub(r"^[^a-z0-9]+", "", slug)
    slug = re.sub(r"[^a-z0-9]+$", "", slug)

    # 7. Return suffix if modified
    if bucket == slug:
        return slug
    else:
        return f"{slug}{bucket_suffix}"


def format_human_readable_size(size: int) -> str:
    """Convert a size in bytes to a human-readable variant."""
    # We will not go higher than petabytes, since the storage doesn't fit more
    unit = {
        "0": "B",
        "1": "KiB",
        "2": "MiB",
        "3": "GiB",
        "4": "TiB",
        "5": "PiB",
    }

    divisions = 0
    size_div: float = size

    while size_div > 1024 and divisions < 5:
        size_div = size_div / 1024
        divisions += 1

    return f"{size_div:.2f} {unit[str(divisions)]}"


def init_opts(
    session: sd_lock_utility.types.SDAPISession,
    migration: sd_connect_s3_migrate_cli.types.MigrationEntry,
) -> sd_lock_utility.types.SDHeaderMigrate:
    """Initialize the required click opts dummy for the migration entry."""
    ret: sd_lock_utility.types.SDHeaderMigrate = {
        "container": migration["name"],
        "project_id": session["openstack_project_id"],
        "project_name": session["openstack_project_name"],
        "owner": "",
        "owner_name": "",
        "openstack_auth_url": session["openstack_auth_url"],
        "sd_connect_address": session["address"],
        "sd_api_token": session["token"],
        "prefix": "",
        "path": "",
        "no_preserve_original": False,
        "no_check_certificate": False,
        "progress": False,
        "debug": False,
        "verbose": False,
        "use_s3": True,
        "ec2_access_key": session["ec2_access_key"],
        "ec2_secret_key": session["ec2_secret_key"],
        "s3_endpoint_url": session["s3_endpoint_url"],
        "to_bucket": migration["convertedName"],
    }

    return ret


async def get_segmented_object_metadata(
    session: sd_lock_utility.types.SDAPISession, key: str
) -> sd_lock_utility.types.OpenstackObjectListingItem:
    """Retrieve the size for a segmented object."""
    return await sd_lock_utility.os_client.openstack_head_object(session, key)


async def parse_object(
    session: sd_lock_utility.types.SDAPISession,
    object: sd_lock_utility.types.OpenstackObjectListingItem,
    segment_objects: list[sd_lock_utility.types.OpenstackObjectListingItem],
) -> sd_connect_s3_migrate_cli.types.MigrationObject:
    """Parse a migration object from the openstack object listing."""
    migration_object: sd_connect_s3_migrate_cli.types.MigrationObject = {
        "key": object["name"],
        "bytes": object["bytes"],
        "headerDone": False,
        "contentDone": False,
        "isSegmented": False,
        "manifestBackup": "",
        "checksumSha256": "",
        "ETag": object["hash"],
        "multipartParts": [],
        "isFUBAR": False,
    }

    # Treating an empty object as segmented
    if object["bytes"] == 0:
        object_metadata = await get_segmented_object_metadata(session, object["name"])
        migration_object["bytes"] = object_metadata["bytes"]
        if object_metadata.get("manifest", ""):
            migration_object["isSegmented"] = True
            migration_object["ETag"] = ""
            migration_object["manifestBackup"] = object_metadata["manifest"]

    # If the object is segmented, use existing segments as multipart parts
    if migration_object["isSegmented"]:
        migration_object["multipartParts"] = [
            {
                "key": migration_object["key"],
                "originalKey": segment_object["name"],
                "checksumSha256": "",
                "bytes": segment_object["bytes"],
                "ETag": segment_object["hash"],
            }
            for segment_object in filter(
                lambda o: o["name"].startswith(
                    "/".join(migration_object["manifestBackup"].split("/")[1:])
                ),
                segment_objects,
            )
        ]

    # If the object is segmented but contains no segments, treat it as a v1 object
    # with a single bucket for objects and segments
    if migration_object["isSegmented"] and not migration_object["multipartParts"]:
        click.echo(
            f"Object {migration_object['key']} without segments is possibly empty or a v1 object."
        )
        v1_segment_objects = await sd_lock_utility.os_client.get_container_objects(
            session,
            prefix="/".join(migration_object["manifestBackup"].split("/")[1:]),
            raw=True,
        )
        if v1_segment_objects:
            click.echo(
                f"Found segments for v1 object {migration_object['key']}, {len(v1_segment_objects)} in total."
            )
            migration_object["multipartParts"] = [
                {
                    "key": migration_object["key"],
                    "originalKey": segment_object["name"],
                    "checksumSha256": "",
                    "bytes": segment_object["bytes"],
                    "ETag": segment_object["hash"],
                }
                for segment_object in v1_segment_objects
            ]

    if migration_object["isSegmented"]:
        # Verify that only the last segment is different in size compared to others
        # Get a list of only segments before the last one (as last one is
        # allowed to be sub 5 MiB)
        supposedly_equisized_segments = sorted(
            migration_object["multipartParts"],
            key=lambda migration_object_part: migration_object_part["originalKey"].split(
                "/"
            )[-1],
        )[:-1]
        if len(
            tuple({segment["bytes"] for segment in supposedly_equisized_segments})
        ) > 1 or len(
            list(
                filter(
                    lambda segment: segment["bytes"] < 5 * 1024 * 1024,
                    supposedly_equisized_segments,
                )
            )
        ):
            click.echo(
                f"Object {object['name']} contains segments of differing size, "
                + "or segments smaller than 5 MiB before the final segment.",
                err=True,
            )
            migration_object["isFUBAR"] = True

    return migration_object


def add_retries_on_disconnect(
    client: aiohttp.ClientSession, retries: int = 3
) -> aiohttp.ClientSession:
    """Patch client with retry functionality on server disconnect."""
    original_request = client._request

    # Do not retry async generators that are not intact
    def can_resend(data: typing.Any) -> bool:
        if inspect.isasyncgen(data):
            return inspect.getasyncgenstate(data) == inspect.AGEN_CREATED
        return data is None or isinstance(data, (bytes, str, dict))

    async def _request(
        method: str, url: typing.Any, **kwargs: typing.Any
    ) -> aiohttp.ClientResponse:
        retry = 0
        while True:
            try:
                return await original_request(method, url, **kwargs)
            except aiohttp.ServerDisconnectedError:
                click.echo(f"Server disconnected on {method} {url}", err=True)
                if retry == retries or not can_resend(kwargs.get("data")):
                    raise
                retry += 1
                click.echo(f"Retrying ({retry}/{retries})", err=True)
                await asyncio.sleep(retry * 0.5)

    client._request = _request  # type: ignore[method-assign, assignment]
    return client


async def wrap_stream_progress(
    body: aiobotocore.response.StreamingBody, t: tqdm.std.tqdm
) -> typing.AsyncGenerator[bytes, None]:
    """Wrap the stream progress in an iterator to display a progress bar."""
    async for chunk in body.iter_chunked(65564):
        t.update(len(chunk))
        yield chunk


async def copy_multipart_part_streaming(
    session: sd_lock_utility.types.SDAPISession,
    opts: sd_lock_utility.types.SDHeaderMigrate,
    migration_object: sd_connect_s3_migrate_cli.types.MigrationObject,
    migration_object_part: sd_connect_s3_migrate_cli.types.MigrationObjectPart,
    upload_id: str,
    progress_bar: tqdm.std.tqdm,
    dry_run: bool = False,
):
    """Copy a multipart part by streaming it through the host connection."""
    # Try generating the object url with standard boto3
    boto3_session = boto3.Session(
        aws_access_key_id=session["ec2_access_key"],
        aws_secret_access_key=session["ec2_secret_key"],
        region_name="default",
    )
    s3 = boto3_session.client("s3", endpoint_url=session["s3_endpoint_url"])
    object_url: str = s3.generate_presigned_url(
        ClientMethod="upload_part",
        Params={
            "Bucket": opts["to_bucket"],
            "Key": migration_object["key"],
            "PartNumber": int(migration_object_part["originalKey"].split("/")[-1]) + 1,
            "UploadId": upload_id,
            # "ChecksumMD5": migration_object_part["ETag"],
        },
        ExpiresIn=(3600 * 4),  # Expire the URL in 4 hours
    )

    async with session["client"].get(
        f"{session['openstack_object_storage_endpoint']}/{migration_object['manifestBackup']}"
        + f"{migration_object_part['originalKey'].split('/')[-1]}",
        headers={
            "X-Auth-Token": await sd_lock_utility.os_client.openstack_get_token(session),
        },
    ) as resp:
        if not dry_run:
            async with session["client"].put(
                object_url,
                headers={
                    # "Checksum-MD5": f"migration_object_part['ETag']",
                    "Content-Length": str(migration_object_part["bytes"]),
                },
                data=wrap_stream_progress(resp.content, progress_bar),
            ) as resp:
                pass
        else:
            progress_bar.update(int(resp.headers["Content-Length"]))


async def copy_object_streaming(
    session: sd_lock_utility.types.SDAPISession,
    opts: sd_lock_utility.types.SDHeaderMigrate,
    migration_object: sd_connect_s3_migrate_cli.types.MigrationObject,
    progress_bar: tqdm.std.tqdm,
    dry_run: bool = False,
):
    """Copy the object in full by streaming it through the host connection."""
    # Try generating the presigned url with standard boto3
    boto3_session = boto3.Session(
        aws_access_key_id=session["ec2_access_key"],
        aws_secret_access_key=session["ec2_secret_key"],
        region_name="default",
    )
    s3 = boto3_session.client(
        "s3",
        endpoint_url=session["s3_endpoint_url"],
        config=botocore.config.Config(
            signature_version="s3v4",
            s3={"addressing_style": "virtual"},
        ),
    )
    object_url: str = s3.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": opts["to_bucket"],
            "Key": migration_object["key"],
            # "ContentMD5": migration_object["ETag"],
        },
        ExpiresIn=(3600 * 4),  # Expire the URL in 4 hours
    )

    async with session["client"].get(
        f"{session['openstack_object_storage_endpoint']}/{session['container']}/{migration_object['key']}",
        headers={
            "X-Auth-Token": await sd_lock_utility.os_client.openstack_get_token(session),
        },
    ) as resp:
        if not dry_run:
            async with session["client"].put(
                object_url,
                headers={
                    # "Content-MD5": migration_object["ETag"],
                    "Content-Length": str(migration_object["bytes"]),
                },
                data=wrap_stream_progress(resp.content, progress_bar),
            ) as resp:
                pass
        else:
            progress_bar.update(int(resp.headers["Content-Length"]))


async def copy_multipart_part_hardware(
    session: sd_lock_utility.types.SDAPISession,
    opts: sd_lock_utility.types.SDHeaderMigrate,
    migration_object: sd_connect_s3_migrate_cli.types.MigrationObject,
    migration_object_part: sd_connect_s3_migrate_cli.types.MigrationObjectPart,
    upload_id: str,
    progress_bar: tqdm.std.tqdm,
    dry_run: bool = False,
):
    """Copy a multipart part by re-linking it in object storage."""
    if not dry_run:
        # Prevent PartNumber starting at 0, it breaks upload
        await session["s3_client"].upload_part_copy(
            Bucket=opts["to_bucket"],
            Key=migration_object["key"],
            PartNumber=int(migration_object_part["originalKey"].split("/")[-1]) + 1,
            UploadId=upload_id,
            CopySource={
                "Bucket": f"{migration_object['manifestBackup'].split("/")[0]}",
                "Key": migration_object_part["originalKey"],
            },
        )
    progress_bar.update(migration_object_part["bytes"])


async def copy_object_hardware(
    session: sd_lock_utility.types.SDAPISession,
    opts: sd_lock_utility.types.SDHeaderMigrate,
    migration_object: sd_connect_s3_migrate_cli.types.MigrationObject,
    progress_bar: tqdm.std.tqdm,
    dry_run: bool = False,
):
    """Copy the object in full by re-linking it in object storage."""
    if not dry_run:
        await session["s3_client"].copy_object(
            Bucket=opts["to_bucket"],
            Key=migration_object["key"],
            CopySource={"Bucket": session["container"], "Key": migration_object["key"]},
        )
    progress_bar.update(migration_object["bytes"])


async def wrap_object_copy(
    session: sd_lock_utility.types.SDAPISession,
    opts: sd_lock_utility.types.SDHeaderMigrate,
    migration_object: sd_connect_s3_migrate_cli.types.MigrationObject,
    s3accessible: bool,
    dry_run: bool = False,
):
    """Copy a whole object by streaming it through the host connection."""
    t = tqdm.tqdm(
        total=migration_object["bytes"],
        desc=f"Migrating file {migration_object['key']}",
        unit="iB",
        unit_scale=True,
        unit_divisor=1024,
        leave=False,
        file=sd_connect_s3_migrate_cli.streams.get_terminal(sys.stderr),
    )

    upload_id: str = ""

    try:
        if migration_object.get("isFUBAR", ""):
            # TODO: handle malformed segments separately later
            # Skip for now to prevent breaking the object
            migration_object["contentDone"] = False
        elif migration_object["isSegmented"] and not migration_object["multipartParts"]:
            # Already ruled out v1 objects: segmented object, but no segments found
            click.echo(
                f"No segments found for object {migration_object['key']}, "
                + "nothing to migrate.",
                err=True,
            )
            migration_object["contentDone"] = False
        elif migration_object["isSegmented"]:
            try:
                mpu = await session["s3_client"].create_multipart_upload(
                    Bucket=opts["to_bucket"], Key=migration_object["key"]
                )
                upload_id = mpu["UploadId"]

                for migration_object_part in migration_object["multipartParts"]:
                    if s3accessible:
                        await copy_multipart_part_hardware(
                            session,
                            opts,
                            migration_object,
                            migration_object_part,
                            upload_id,
                            t,
                            dry_run,
                        )
                    else:
                        await copy_multipart_part_streaming(
                            session,
                            opts,
                            migration_object,
                            migration_object_part,
                            upload_id,
                            t,
                            dry_run,
                        )
            finally:
                try:
                    # Try finishing the multipart upload
                    await session["s3_client"].complete_multipart_upload(
                        Bucket=opts["to_bucket"],
                        Key=migration_object["key"],
                        UploadId=upload_id,
                        MultipartUpload={
                            "Parts": [
                                {
                                    "ETag": part["ETag"],
                                    "PartNumber": int(part["originalKey"].split("/")[-1])
                                    + 1,
                                }
                                for part in migration_object["multipartParts"]
                            ]
                        },
                    )
                    migration_object["contentDone"] = True
                except Exception as e:
                    # In case there's a failure, abort the upload
                    click.echo(
                        f"Failed to migrate object {migration_object['key']}", err=True
                    )
                    click.echo(f"Got exception {e}", err=True)
                    await session["s3_client"].abort_multipart_upload(
                        Bucket=opts["to_bucket"],
                        Key=migration_object["key"],
                        UploadId=upload_id,
                    )
                    migration_object["contentDone"] = False
        else:
            try:
                if session["container"] == opts["to_bucket"]:
                    # Not segmented, same target:
                    # no migration needed, copy will error with invalid request
                    t.update(migration_object["bytes"])
                elif s3accessible:
                    await copy_object_hardware(
                        session, opts, migration_object, t, dry_run
                    )
                else:
                    await copy_object_streaming(
                        session, opts, migration_object, t, dry_run
                    )
                migration_object["contentDone"] = True
            except Exception:
                migration_object["contentDone"] = False
    finally:
        # Remember to wipe the object specific progress bar, as we don't need it
        t.close()


def handle_invalid_token(
    data_dir: str,
    session: sd_lock_utility.types.SDAPISession,
    migration: sd_connect_s3_migrate_cli.types.MigrationBucketList,
):
    """Save the migration state when invalid API token encountered."""
    click.echo("Invalid SD API token. Aborting.", err=True)
    # Clear token
    sd_connect_s3_migrate_cli.state.save_migration_state(
        data_dir,
        session["openstack_username"],
        b"",
        {
            "id": session["openstack_project_id"],
            "name": session["openstack_project_name"],
        },
        migration,
    )


async def preserve_bucket_owner_access(
    opts: sd_lock_utility.types.SDCommandBaseOptions,
    session: sd_lock_utility.types.SDAPISession,
    bucket: str,
):
    """Ensure that the bucket access preservation policy exists."""
    # Retrieve the old bucket policy
    try:
        policy: sd_lock_utility.types.AWSBucketPolicy = (
            await sd_lock_utility.s3_client.s3_get_bucket_policy(opts, session, bucket)
        )
    except botocore.exceptions.ClientError as e:
        if e.response["ResponseMetadata"]["HTTPStatusCode"] == 400:
            # We don't concern ourselves with error 400, as these buckets will
            # get migrated conventionally
            return
        if e.response["Error"]["Code"] == "NoSuchBucket":
            # Bucket (e.g. segments) doesn't exist
            return
    except botocore.exceptions.ParamValidationError:
        # Bucket name validation checks as well
        return

    old_policy = copy.deepcopy(policy)

    # Check if the old policy already contains the access preservation
    def check_statement(
        statement: sd_lock_utility.types.AWSBucketPolicyStatement, project_id: str
    ) -> bool:
        """Check if the statement should be kept."""
        return not (
            statement["Sid"] == "GrantSDConnectPreserveOwnerAccess"
            and project_id not in statement["Principal"]["AWS"]
        )

    # Filter out non-conforming preserve statements (owned by wrong project)
    policy["Statement"] = [
        statement
        for statement in policy["Statement"]
        if check_statement(statement, session["openstack_project_id"])
    ]
    # Only add the owner access preservation if statement doesn't already exist
    if f"arn:aws:iam::{session['openstack_project_id']}:root" not in {
        statement["Principal"]["AWS"]
        for statement in policy["Statement"]
        if statement["Sid"] == "GrantSDConnectPreserveOwnerAccess"
    }:
        # Add the preservation policy to the statement
        policy["Statement"].append(
            {
                "Sid": "GrantSDConnectPreserveOwnerAccess",
                "Effect": "Allow",
                "Principal": {
                    "AWS": f"arn:aws:iam::{session['openstack_project_id']}:root",
                },
                "Action": [
                    "s3:*",
                ],
                "Resource": [
                    f"arn:aws:s3:::{bucket}",
                    f"arn:aws:s3:::{bucket}/*",
                ],
            }
        )

    # Update the policy if it has changed
    if policy != old_policy:
        # Not catching exceptions, as accessing bucket should not be able to fail
        # at this point of execution
        await sd_lock_utility.s3_client.s3_add_bucket_policy(
            opts, session, bucket, policy
        )


async def migrate_shares_db(
    session: sd_lock_utility.types.SDAPISession,
    bucket: str,
):
    """Retrieve bucket policy, vault whitelist, add share to SD Connect sharing database."""
    # Get bucket policy
    resp = await session["s3_client"].get_bucket_policy(Bucket=bucket)
    if resp["Policy"] is not None:
        policy = json.loads(resp["Policy"])
        statements = [
            s
            for s in policy["Statement"]
            if s["Sid"] == "GrantSDConnectSharedAccessToProject"
        ]
        for statement in statements:
            try:
                # Analyze statements and retrieve sharing whitelist
                principal = statement["Principal"]["AWS"]
                match = re.search("::([0-9a-fA-F]+):root$", principal)
                receiver: str
                if match:
                    receiver = match.group(1)
                read: bool = "s3:GetObject" in statement["Action"]
                write: bool = "s3:PutObject" in statement["Action"]
                # Check vault sharing
                vault_sharing: sd_lock_utility.types.VaultSharedProjectId | None = (
                    await sd_lock_utility.client.check_folder_share_whitelist(
                        session,
                        bucket,
                        receiver,
                    )
                )
                whitelisted: bool = vault_sharing is not None

                await sd_lock_utility.client.add_share_to_sharing_db(
                    session,
                    bucket,
                    receiver,
                    read,
                    write,
                    whitelisted,
                )
            except sd_lock_utility.exceptions.InvalidShareAccess:
                click.echo(
                    f"Incongruous bucket policy and sharing whitelist on bucket {bucket}:",
                    err=True,
                )
                click.echo(
                    f"Receiver {receiver}, read: {read}, write: {write}, whitelisted: {whitelisted}",
                    err=True,
                )
                continue


async def initialize_conversion_client_wrapper(
    username: str,
    keystone_host: str,
    data_dir: str,
    dry_run: bool,
) -> int:
    """Add wrapper for proper closing of aiohttp client."""
    # Borrowing the relevant code and functionality from sd-lock-util
    # Initialize the session as empty, we'll populate it in a different order
    # than normal in sd-lock-util
    lock_util_session: sd_lock_utility.types.SDAPISession = (
        await sd_lock_utility.client.open_session(
            "placeholder-token",
            "placeholder-address",
            "placeholder-project-id",
            "placeholder-project-name",
            "placeholder-bucket",
            "placeholder-os-auth-url",
            "",
            "",
            "",
            "",
            "",
            False,
            True,
        )
    )
    # Add the client
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(
            ssl=sd_lock_utility.common.get_ssl_context(lock_util_session),
        ),
        timeout=aiohttp.ClientTimeout(
            total=(3600 * 8),  # Allow request to run for 8 hours
            connect=240,
            sock_connect=60,
            sock_read=600,
        ),
    ) as client:
        lock_util_session["client"] = add_retries_on_disconnect(client)
        return await initialize_conversion(
            lock_util_session,
            username,
            keystone_host,
            data_dir,
            dry_run,
        )


async def check_migration_report_name_match(
    session: sd_lock_utility.types.SDAPISession,
    source_bucket: str,
    dest_bucket: str,
) -> bool:
    """Check if migration report matches given source bucket."""
    try:
        resp = await session["s3_client"].get_object(
            Bucket=dest_bucket, Key="migration-report-latest.json"
        )
        body = await resp["Body"].read()
        content = json.loads(body)
        if content["name"] == source_bucket:
            return True
    except Exception:
        return False

    return False


async def get_destination_bucket(
    session: sd_lock_utility.types.SDAPISession,
    opts: sd_lock_utility.types.SDHeaderMigrate,
    project_buckets: list[sd_connect_s3_migrate_cli.types.OpenstackBucket],
    source_bucket: str,
) -> str:
    """Determine s3-compatible destination bucket for migration."""
    dest_bucket = ""
    converted_name = convert_bucket_name(source_bucket, "-conv")

    if converted_name != source_bucket:
        # Check if desired destination bucket exists
        try:
            await sd_lock_utility.s3_client.s3_check_container(
                session, opts, converted_name
            )
            # Bucket exists and accessible. Check for migration report
            reuse_bucket = await check_migration_report_name_match(
                session, source_bucket, converted_name
            )
            if reuse_bucket:
                dest_bucket = converted_name
            else:
                # Check if other buckets fit the naming pattern
                base_name = converted_name.removesuffix("-conv")
                regex = re.compile(rf"^{base_name}-[0-9a-f]{{4}}-conv$")
                matched_buckets = [b for b in project_buckets if regex.match(b["name"])]
                # Check potential dest buckets for migration reports
                for bucket in matched_buckets:
                    found = await check_migration_report_name_match(
                        session, source_bucket, bucket["name"]
                    )
                    if found:
                        dest_bucket = bucket["name"]
                        break
                if not dest_bucket:
                    # Existing bucket cannot be used
                    raise sd_lock_utility.exceptions.NoContainerAccess
        except sd_lock_utility.exceptions.ContainerNotFound:
            # Bucket doesn't exist. Create
            # Need to override the session bucket to force s3 to verify the new one
            session["container"] = converted_name
            await sd_lock_utility.s3_client.s3_create_container(session, opts)
            dest_bucket = converted_name
            session["container"] = source_bucket
        except sd_lock_utility.exceptions.NoContainerAccess:
            # Create bucket with randomised suffix
            suffix = f"-{uuid.uuid4().hex[:4]}-conv"
            randomised_name = convert_bucket_name(source_bucket, suffix)
            session["container"] = randomised_name
            await sd_lock_utility.s3_client.s3_create_container(session, opts)
            dest_bucket = randomised_name
            session["container"] = source_bucket
    else:
        dest_bucket = source_bucket

    if not dest_bucket:
        raise sd_lock_utility.exceptions.NoContainerAccess

    click.echo(f"Will use {dest_bucket} as the destination bucket for {source_bucket}")

    return dest_bucket


async def prepare_migration_entry(
    bucket_session: sd_lock_utility.types.SDAPISession,
    project_buckets: list[sd_connect_s3_migrate_cli.types.OpenstackBucket],
    bucket: sd_connect_s3_migrate_cli.types.OpenstackBucket,
) -> sd_connect_s3_migrate_cli.types.MigrationEntry:
    """Prepare a migration entry for saving migration state."""
    # Use session copy not to inadvertently modify it (creating s3 bucket in get_destination_bucket)
    session = bucket_session.copy()
    # Fetch a list of the bucket objects
    bucket_objects = await sd_lock_utility.os_client.get_container_objects(
        session, raw=True
    )
    segment_objects: list[sd_lock_utility.types.OpenstackObjectListingItem] = []

    # Filter out the possible segment objects from v1 file format
    bucket_objects = [
        bucket_object
        for bucket_object in bucket_objects
        if not bucket_object["name"].startswith(".segments/")
    ]

    bucket_bytes = bucket["bytes"]
    if segment_bucket := list(
        filter(lambda b: b["name"] == f"{bucket['name']}_segments", project_buckets)
    ):
        click.echo(
            f"Matching segments bucket found for {bucket['name']}, caching segment bucket contents"
        )
        bucket_bytes += segment_bucket[0]["bytes"]
        segment_session = session.copy()
        segment_session["container"] = segment_session["container"] + "_segments"
        segment_objects = await sd_lock_utility.os_client.get_container_objects(
            segment_session, raw=True
        )

    migration_entry: sd_connect_s3_migrate_cli.types.MigrationEntry = {
        "name": bucket["name"],
        "convertedName": "",
        "bytes": bucket_bytes,
        "bytesDone": 0,
        "totalObjects": len(bucket_objects),
        "totalObjectsDone": 0,
        "totalHeaders": len(bucket_objects),
        "totalHeadersDone": 0,
        "currentlyMigrating": False,
        "sharingMigrated": False,
        "headersMigrated": False,
        "currentlyMigratingFile": "",
        "conversionNeed": 0,
        "objects": [
            await parse_object(session, o, segment_objects) for o in bucket_objects
        ],
    }

    # Get destination bucket name
    tmp_opts = init_opts(session, migration_entry)
    await sd_lock_utility.os_client.init_s3_credentials(session)

    s3_config = botocore.config.Config(
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
    )

    async with aioboto3.Session().client(
        service_name="s3",
        endpoint_url=session["s3_endpoint_url"],
        aws_access_key_id=session["ec2_access_key"],
        aws_secret_access_key=session["ec2_secret_key"],
        config=s3_config,
    ) as s3:
        session["s3_client"] = s3

        converted_name = await get_destination_bucket(
            session, tmp_opts, project_buckets, bucket["name"]
        )

        migration_entry["convertedName"] = converted_name
        migration_entry["conversionNeed"] = int(bucket["name"] != converted_name)

        return migration_entry


def get_name_column_width() -> int:
    """Width for each name column: split the free terminal space, capped at max_name_width."""
    max_name_width: int = 63
    fixed_columns_width: int = 11 + 10 + 12 + 11 + 5
    terminal_width = shutil.get_terminal_size().columns
    available_name_width = (terminal_width - fixed_columns_width) // 2
    return min(max_name_width, available_name_width)


def render_table_headers():
    """Render the report table headers."""
    name_before_header: str = "Name before"
    name_after_header: str = "Name after"
    size_before_header: str = "Size before"
    size_after_header: str = "Size after"
    items_before_header: str = "Items before"
    items_after_header: str = "Items after"
    name_width = get_name_column_width()
    return (
        f"{name_before_header:<{name_width}.{name_width}s} "
        f"{name_after_header:<{name_width}.{name_width}s} "
        f"{size_before_header:>11.11s} "
        f"{size_after_header:>10.10s} "
        f"{items_before_header:>12.12s} "
        f"{items_after_header:>11.11s}"
    )


def render_table_row(migration_bucket: sd_connect_s3_migrate_cli.types.MigrationEntry):
    """Render a single table row of the migration report table."""
    name_width = get_name_column_width()
    return (
        f"{migration_bucket['name']:<{name_width}.{name_width}s} "
        f"{migration_bucket['convertedName']:<{name_width}.{name_width}s} "
        f"{format_human_readable_size(migration_bucket['bytes']):>11.11s} "
        f"{format_human_readable_size(migration_bucket['bytesDone']):>10.10s} "
        f"{migration_bucket['totalObjects']:>12d} "
        f"{migration_bucket['totalObjectsDone']:>11d}"
    )


def print_out_migration_results(
    migration: sd_connect_s3_migrate_cli.types.MigrationBucketList,
):
    """Print the migration report in a human readable table."""
    fixed_columns_width: int = 11 + 10 + 12 + 11 + 5
    row_width: int = get_name_column_width() * 2 + fixed_columns_width
    [
        print(row)
        for row in [render_table_headers()]
        + ["#" + "-" * (row_width - 2) + "#"]
        + [render_table_row(migration_bucket) for migration_bucket in migration]
    ]


def validate_url(input: str) -> str:
    """Verify user input to be a valid url."""
    u = urlsplit(input)
    if u.scheme in ["https", "http"] and u.netloc:
        return input

    raise click.BadParameter("Please provide a valid URL")


def validate_token_format(input: str) -> str:
    """Verify user input to be a valid token format secrets.token_hex(64)."""
    token_re = re.compile(r"[0-9a-f]{128}")
    if token_re.fullmatch(input):
        return input

    raise click.BadParameter("Please provide a valid token")


async def initialize_conversion(
    lock_util_session: sd_lock_utility.types.SDAPISession,
    username: str,
    keystone_host: str,
    data_dir: str,
    dry_run: bool,
) -> int:
    """Initialize the required parameters for a conversion process."""
    ret = 0

    # Clear the auth url
    lock_util_session["openstack_auth_url"] = ""

    click.echo(
        f"Using {sd_connect_s3_migrate_cli.__name__} version {sd_connect_s3_migrate_cli.__version__}"
    )

    # Handle the possible previous migration
    previous_state: sd_connect_s3_migrate_cli.types.MigrationState = (
        sd_connect_s3_migrate_cli.state.load_migration_state(data_dir)  # type: ignore
    )
    continue_migration: bool = False
    if previous_state is not None:
        # Continuing from previous state
        click.echo(
            f"Discovered an interrupted migration for project {previous_state['project']['name']}"
        )
        click.echo(
            f"Previous migration was interrupted at {datetime.datetime.fromtimestamp(previous_state['timestamp']).isoformat()}"
        )
        click.echo("Following buckets are being migrated: ")
        for aborted_bucket in previous_state["buckets"]:
            click.echo(f"{aborted_bucket['name']} --> {aborted_bucket['convertedName']}")

        continue_migration = click.confirm(
            "Do you want to continue the interrupted migration?", default=False
        )

    # Retrieve the login infromation via CLI if it was not provided
    if continue_migration:
        lock_util_session["openstack_username"] = previous_state["username"]
    else:
        if previous_state is not None:
            sd_connect_s3_migrate_cli.state.cancel_migration(data_dir)
        click.echo("Starting a new migration.")
        lock_util_session["openstack_username"] = os.environ.get("OS_USERNAME", username)
        if not lock_util_session["openstack_username"]:
            lock_util_session["openstack_username"] = click.prompt(
                "Please enter your CSC username", default=""
            )
            if not lock_util_session["openstack_username"]:
                click.echo("No username was provided. Aborting.", err=True)
                return 1

    lock_util_session["openstack_password"] = os.environ.get("OS_PASSWORD", "")
    lock_util_session["openstack_token"] = os.environ.get("OS_AUTH_TOKEN", "")
    if (
        not lock_util_session["openstack_password"]
        and not lock_util_session["openstack_token"]
    ):
        lock_util_session["openstack_password"] = click.prompt(
            "Please enter your CSC password", default="", hide_input=True
        )
        if not lock_util_session["openstack_password"]:
            click.echo("No password was provided. Aborting.", err=True)
            return 1

    # Retrieve the Keystone auht URL via CLI if it was not provided
    lock_util_session["openstack_auth_url"] = os.environ.get("OS_AUTH_URL", keystone_host)
    if not lock_util_session["openstack_auth_url"]:
        lock_util_session["openstack_auth_url"] = click.prompt(
            "Please enter the authentication API address",
            default="https://pouta.csc.fi:5001/v3",
            value_proc=validate_url,
        )

    # Retrieve the SD Connect API address via CLI if it was not provided
    lock_util_session["address"] = os.environ.get("SD_CONNECT_API_ADDRESS", "")
    if not lock_util_session["address"]:
        lock_util_session["address"] = click.prompt(
            "Please enter the SD Connect API address",
            default="https://sd-connect.csc.fi",
            value_proc=validate_url,
        )

    # Select the project to use, unless it was provided
    lock_util_session["openstack_project_id"] = os.environ.get("OS_PROJECT_ID", "")
    lock_util_session["openstack_project_name"] = os.environ.get("OS_PROJECT_NAME", "")
    lock_util_session["openstack_user_domain"] = os.environ.get(
        "OS_USER_DOMAIN_NAME", "Default"
    )

    if (
        not lock_util_session["openstack_project_id"]
        or not lock_util_session["openstack_project_name"]
    ):
        try:
            projects: sd_lock_utility.types.OpenstackProjectList = (
                await sd_lock_utility.os_client.openstack_get_projects(lock_util_session)
            )
        except sd_lock_utility.exceptions.Unauthorized:
            click.echo("Incorrect Openstack password. Aborting.", err=True)
            return 1
        except Exception:
            click.echo("Projects could not be retrieved. Aborting.", err=True)
            return 4

        if continue_migration:
            # Check that the interrupted migration project is available
            if previous_state["project"]["id"] not in [
                project["id"]
                for project in filter(
                    lambda project: project["id"] == previous_state["project"]["id"],
                    projects["projects"],
                )
            ]:
                click.echo(
                    f"Project {previous_state['project']['name']} not in projects listed in authentication."
                )
                if click.confirm(
                    "Do you want to cancel the previous migration and abort?",
                    default=True,
                ):
                    sd_connect_s3_migrate_cli.state.cancel_migration(data_dir)
                return 3

            lock_util_session["openstack_project_id"] = previous_state["project"]["id"]
            lock_util_session["openstack_project_name"] = previous_state["project"][
                "name"
            ]
        elif (
            lock_util_session["openstack_project_id"]
            and not lock_util_session["openstack_project_name"]
        ):
            lock_util_session["openstack_project_name"] = list(
                filter(
                    lambda project: project["id"]
                    == lock_util_session["openstack_project_id"],
                    projects["projects"],
                )
            )[0]["name"]
        else:
            message = ""
            while True:
                project = sd_connect_s3_migrate_cli.select.select_projects(
                    projects["projects"], message
                )
                if project is None:
                    click.echo("Migration cancelled.")
                    return 1
                elif len(project) > 1:
                    message = "Please select only one project."
                elif len(project) == 0:
                    message = "Please select a project."
                else:
                    break

            lock_util_session["openstack_project_id"] = project[0]["id"]
            lock_util_session["openstack_project_name"] = project[0]["name"]

    click.echo(f"Selected project id: {lock_util_session['openstack_project_id']}")
    click.echo(f"Selected project name: {lock_util_session['openstack_project_name']}")

    # Retrieve the SD Connect API token via CLI if it was not provided
    sd_connect_api_token: str = os.environ.get("SD_CONNECT_API_TOKEN", "")
    if continue_migration:
        sd_connect_api_token = previous_state["apiToken"]
    if not sd_connect_api_token:
        sd_connect_api_token = click.prompt(
            "Please enter the SD Connect API token", value_proc=validate_token_format
        )

    lock_util_session["token"] = sd_connect_api_token.encode("utf-8")

    # Clear the unscoped token from the openstack session and reauth
    lock_util_session["openstack_token"] = ""  # nosec
    try:
        await sd_lock_utility.os_client.openstack_get_token(lock_util_session)
    except Exception:
        click.echo("Failed to retrieve the scoped Openstack token. Aborting...", err=True)
        return 2

    all_buckets = await sd_lock_utility.os_client.get_containers(lock_util_session)

    # Select the buckets to migrate
    if not continue_migration:
        filtered_buckets = [b for b in all_buckets if not b["name"].endswith("_segments")]

        click.echo(f"Got in total {len(filtered_buckets)} buckets from the listing.")

        message = ""
        while True:
            buckets: list[sd_connect_s3_migrate_cli.types.OpenstackBucket] = (
                sd_connect_s3_migrate_cli.select.select_buckets(filtered_buckets, message)  # type: ignore
            )

            if buckets is None:
                click.echo("Migration cancelled.")
                return
            elif len(buckets) < 1:
                message = "Please select at least one bucket for migration."
            else:
                break

        if len(buckets) > 1:
            click.echo(f"Selected {len(buckets)} for migration.")
        else:
            click.echo(f"Selected bucket \"{buckets[0]['name']}\" for migration.")

    bucket_sessions: dict[str, sd_lock_utility.types.SDAPISession] = {}

    # Initialize the migration status
    migration: sd_connect_s3_migrate_cli.types.MigrationBucketList = []
    if continue_migration:
        migration = previous_state["buckets"]

        for migration_bucket in migration:
            bucket_session = lock_util_session.copy()
            bucket_session["container"] = migration_bucket["name"]
            bucket_sessions[migration_bucket["name"]] = bucket_session
    else:
        for bucket in buckets:
            # Copy the bucket respective session for sd lock util
            bucket_session = lock_util_session.copy()
            bucket_session["container"] = bucket["name"]
            bucket_sessions[bucket["name"]] = bucket_session

            try:
                migration_entry = await prepare_migration_entry(
                    bucket_session, all_buckets, bucket
                )
                migration.extend([migration_entry])
                sd_connect_s3_migrate_cli.state.save_migration_state(
                    data_dir,
                    lock_util_session["openstack_username"],
                    lock_util_session["token"],
                    {
                        "id": lock_util_session["openstack_project_id"],
                        "name": lock_util_session["openstack_project_name"],
                    },
                    migration,
                )
            except sd_lock_utility.exceptions.Unauthorized:
                click.echo("Invalid SD API token. Aborting.", err=True)
                return 1
            except sd_lock_utility.exceptions.NoContainerAccess:
                click.echo(
                    f"Failed to determine destination bucket for {bucket["name"]}",
                    err=True,
                )
                return 2

    # Check if there are malformed segments that will cause errors
    if any(obj.get("isFUBAR") for bucket in migration for obj in bucket["objects"]):
        click.echo(
            "Migrated buckets contain at least one file that cannot be migrated using this tool "
            "(i.e. created using a very old version of SD Connect). Contact servicedesk@csc.fi "
            "for help with migration of these files.",
            err=True,
        )
        if not click.confirm(
            "Press enter to acknowledge the message and continue (or n to abort).",
            default=True,
        ):
            return 11

    # Migrate the contents of the buckets
    for migration_bucket in migration:
        if (
            migration_bucket["totalObjects"] == migration_bucket["totalObjectsDone"]
            and migration_bucket["sharingMigrated"]
            and migration_bucket["headersMigrated"]
        ):
            click.echo(f"Skipping bucket {migration_bucket['name']} as already migrated.")
            continue

        click.echo(f"Migrating bucket {migration_bucket['name']}")

        migration_bucket["currentlyMigrating"] = True

        # Initialize session and ec2 credentials
        session = bucket_sessions[migration_bucket["name"]]
        tmp_opts = init_opts(session, migration_bucket)
        await sd_lock_utility.os_client.init_s3_credentials(session)

        s3_config = botocore.config.Config(
            read_timeout=600,
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        )

        async with aioboto3.Session().client(
            service_name="s3",
            endpoint_url=session["s3_endpoint_url"],
            aws_access_key_id=session["ec2_access_key"],
            aws_secret_access_key=session["ec2_secret_key"],
            config=s3_config,
        ) as s3:
            session["s3_client"] = s3

            # Ensure bucket access when using s3
            try:
                click.echo(f"Preserving access for bucket {migration_bucket['name']}")
                await preserve_bucket_owner_access(
                    tmp_opts, session, migration_bucket["name"]
                )
                await preserve_bucket_owner_access(
                    tmp_opts, session, f"{migration_bucket['name']}_segments"
                )
            except Exception as e:
                click.echo(
                    f"Failed to migrate bucket {migration_bucket['name']}. Traceback: ",
                    err=True,
                )
                click.echo(e, err=True)
                continue

            # Migrate bucket objects
            # Check if source bucket is accessible with s3
            s3_accessible = True

            if migration_bucket["name"] != migration_bucket["convertedName"]:
                try:
                    await sd_lock_utility.s3_client.s3_check_container(
                        session, tmp_opts, migration_bucket["name"]
                    )
                except sd_lock_utility.exceptions.S3IncompatibleBucketName:
                    s3_accessible = False
                except botocore.exceptions.ParamValidationError:
                    s3_accessible = False

            # Start the file migration
            for migration_object in tqdm.tqdm(
                migration_bucket["objects"],
                desc=f"Concatenating files to bucket {migration_bucket['convertedName']}",
                file=sd_connect_s3_migrate_cli.streams.get_terminal(sys.stderr),
            ):
                if migration_object["contentDone"]:
                    continue

                migration_bucket["currentlyMigratingFile"] = migration_object["key"]
                # Migrate the object content
                await wrap_object_copy(
                    session, tmp_opts, migration_object, s3_accessible, dry_run
                )
                if migration_object["contentDone"]:
                    migration_bucket["totalObjectsDone"] += 1
                    migration_bucket["bytesDone"] += migration_object["bytes"]

                sd_connect_s3_migrate_cli.state.save_migration_state(
                    data_dir,
                    lock_util_session["openstack_username"],
                    lock_util_session["token"],
                    {
                        "id": lock_util_session["openstack_project_id"],
                        "name": lock_util_session["openstack_project_name"],
                    },
                    migration,
                )

            migration_bucket["currentlyMigratingFile"] = ""

            # Migrate bucket headers
            click.echo(f"Migrating headers for bucket {migration_bucket['name']}")
            if not dry_run and not migration_bucket["headersMigrated"]:
                try:
                    await sd_lock_utility.migrate.bucket_copy_headers(
                        tmp_opts, session.copy()
                    )
                except sd_lock_utility.exceptions.Unauthorized:
                    handle_invalid_token(data_dir, lock_util_session, migration)
                    return 1
                except sd_lock_utility.exceptions.NoKey:
                    click.echo(
                        "Failed to retrieve project public key for header migration.",
                        err=True,
                    )

                migration_bucket["totalHeadersDone"] = len(migration_bucket["objects"])
                migration_bucket["headersMigrated"] = True
                for migration_object in migration_bucket["objects"]:
                    migration_object["headerDone"] = True

                sd_connect_s3_migrate_cli.state.save_migration_state(
                    data_dir,
                    lock_util_session["openstack_username"],
                    lock_util_session["token"],
                    {
                        "id": lock_util_session["openstack_project_id"],
                        "name": lock_util_session["openstack_project_name"],
                    },
                    migration,
                )

            # Migrate bucket sharing
            click.echo(f"Migrating sharing for bucket {migration_bucket['name']}")
            if not dry_run and not migration_bucket["sharingMigrated"]:
                try:
                    await sd_lock_utility.migrate.convert_bucket_acl(
                        tmp_opts, session.copy()
                    )
                except sd_lock_utility.exceptions.Unauthorized:
                    handle_invalid_token(data_dir, lock_util_session, migration)
                    return 1

                # Add shares to SD Connect DB
                # Swallow errors since UI has a sharing DB sync
                try:
                    await migrate_shares_db(session, migration_bucket["convertedName"])
                except Exception:
                    click.echo(
                        f"Error adding {migration_bucket["convertedName"]} sharing entries to DB",
                        err=True,
                    )

                migration_bucket["sharingMigrated"] = True

                sd_connect_s3_migrate_cli.state.save_migration_state(
                    data_dir,
                    lock_util_session["openstack_username"],
                    lock_util_session["token"],
                    {
                        "id": lock_util_session["openstack_project_id"],
                        "name": lock_util_session["openstack_project_name"],
                    },
                    migration,
                )

            migration_bucket["currentlyMigrating"] = False

            # Add the migration report to the bucket
            await session["s3_client"].put_object(
                Body=json.dumps(migration_bucket),
                Bucket=migration_bucket["convertedName"],
                Key="migration-report-latest.json",
            )

            sd_connect_s3_migrate_cli.state.save_migration_state(
                data_dir,
                lock_util_session["openstack_username"],
                lock_util_session["token"],
                {
                    "id": lock_util_session["openstack_project_id"],
                    "name": lock_util_session["openstack_project_name"],
                },
                migration,
            )

    click.echo("Migration finished, finishing the migration state.")
    finished_path: str = sd_connect_s3_migrate_cli.state.finish_migration(data_dir)

    click.echo(f"Migration report was saved as {finished_path}.")
    click.echo(
        f"""Migration report contains {
        sum([bucket['totalObjectsDone'] for bucket in migration])
    } migrated files, consuming {
        format_human_readable_size(
            sum([bucket['bytesDone'] for bucket in migration])
        )
    } of storage space."""
    )

    print_out_migration_results(migration)

    ret = await sd_connect_s3_migrate_cli.delete.clean_up_migration(
        lock_util_session,
        migration,
        DEBUG_MODE,
    )

    return ret
