# Copyright (c) 2022, Frappe Technologies Pvt. Ltd. and Contributors
# License: MIT. See LICENSE
import base64
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from typing import TYPE_CHECKING
from unittest.mock import patch

import frappe
from frappe import _
from frappe.core.api.file import (
	create_new_folder,
	get_attached_images,
	get_files_in_folder,
	move_file,
	unzip_file,
)
from frappe.core.doctype.file.file import get_permission_query_conditions, has_permission
from frappe.exceptions import ValidationError
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_files_path, get_url
from frappe.utils.file_manager import save_file

if TYPE_CHECKING:
	from frappe.core.doctype.file.file import File

test_content1 = "Hello"
test_content2 = "Hello World"


def make_test_doc(ignore_permissions=False):
	d = frappe.new_doc("ToDo")
	d.description = "Test"
	d.assigned_by = frappe.session.user
	d.save(ignore_permissions)
	return d.doctype, d.name


@contextmanager
def make_test_image_file():
	file_path = frappe.get_app_path("frappe", "tests/data/sample_image_for_optimization.jpg")
	with open(file_path, "rb") as f:
		file_content = f.read()

	test_file = frappe.get_doc(
		{"doctype": "File", "file_name": "sample_image_for_optimization.jpg", "content": file_content}
	).insert()
	# remove those flags
	_test_file: "File" = frappe.get_doc("File", test_file.name)

	try:
		yield _test_file
	finally:
		_test_file.delete()


class TestSimpleFile(FrappeTestCase):
	def setUp(self):
		self.attached_to_doctype, self.attached_to_docname = make_test_doc()
		self.test_content = test_content1
		_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test1.txt",
				"attached_to_doctype": self.attached_to_doctype,
				"attached_to_name": self.attached_to_docname,
				"content": self.test_content,
			}
		)
		_file.save()
		self.saved_file_url = _file.file_url

	def test_save(self):
		_file = frappe.get_doc("File", {"file_url": self.saved_file_url})
		content = _file.get_content()
		self.assertEqual(content, self.test_content)


class TestBase64File(FrappeTestCase):
	def setUp(self):
		self.attached_to_doctype, self.attached_to_docname = make_test_doc()
		self.test_content = base64.b64encode(test_content1.encode("utf-8"))
		_file: "File" = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test_base64.txt",
				"attached_to_doctype": self.attached_to_doctype,
				"attached_to_name": self.attached_to_docname,
				"content": self.test_content,
				"decode": True,
			}
		)
		_file.save()
		self.saved_file_url = _file.file_url

	def test_saved_content(self):
		_file = frappe.get_doc("File", {"file_url": self.saved_file_url})
		content = _file.get_content()
		self.assertEqual(content, test_content1)


class TestSameFileName(FrappeTestCase):
	def test_saved_content(self):
		self.attached_to_doctype, self.attached_to_docname = make_test_doc()
		self.test_content1 = test_content1
		self.test_content2 = test_content2
		_file1 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "testing.txt",
				"attached_to_doctype": self.attached_to_doctype,
				"attached_to_name": self.attached_to_docname,
				"content": self.test_content1,
			}
		)
		_file1.save()
		_file2 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "testing.txt",
				"attached_to_doctype": self.attached_to_doctype,
				"attached_to_name": self.attached_to_docname,
				"content": self.test_content2,
			}
		)
		_file2.save()
		self.saved_file_url1 = _file1.file_url
		self.saved_file_url2 = _file2.file_url

		_file = frappe.get_doc("File", {"file_url": self.saved_file_url1})
		content1 = _file.get_content()
		self.assertEqual(content1, self.test_content1)
		_file = frappe.get_doc("File", {"file_url": self.saved_file_url2})
		content2 = _file.get_content()
		self.assertEqual(content2, self.test_content2)

	def test_saved_content_private(self):
		_file1 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "testing-private.txt",
				"content": test_content1,
				"is_private": 1,
			}
		).insert()
		_file2 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "testing-private.txt",
				"content": test_content2,
				"is_private": 1,
			}
		).insert()

		_file = frappe.get_doc("File", {"file_url": _file1.file_url})
		self.assertEqual(_file.get_content(), test_content1)

		_file = frappe.get_doc("File", {"file_url": _file2.file_url})
		self.assertEqual(_file.get_content(), test_content2)


class TestSameContent(FrappeTestCase):
	def setUp(self):
		self.attached_to_doctype1, self.attached_to_docname1 = make_test_doc()
		self.attached_to_doctype2, self.attached_to_docname2 = make_test_doc()
		self.test_content1 = test_content1
		self.test_content2 = test_content1
		self.orig_filename = "hello.txt"
		self.dup_filename = "hello2.txt"
		_file1 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": self.orig_filename,
				"attached_to_doctype": self.attached_to_doctype1,
				"attached_to_name": self.attached_to_docname1,
				"content": self.test_content1,
			}
		)
		_file1.save()

		_file2 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": self.dup_filename,
				"attached_to_doctype": self.attached_to_doctype2,
				"attached_to_name": self.attached_to_docname2,
				"content": self.test_content2,
			}
		)

		_file2.save()

	def test_saved_content(self):
		self.assertFalse(os.path.exists(get_files_path(self.dup_filename)))

	def test_attachment_limit(self):
		doctype, docname = make_test_doc()
		from frappe.custom.doctype.property_setter.property_setter import make_property_setter

		limit_property = make_property_setter(
			"ToDo", None, "max_attachments", 1, "int", for_doctype=True
		)
		file1 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test-attachment",
				"attached_to_doctype": doctype,
				"attached_to_name": docname,
				"content": "test",
			}
		)

		file1.insert()

		file2 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test-attachment",
				"attached_to_doctype": doctype,
				"attached_to_name": docname,
				"content": "test2",
			}
		)

		self.assertRaises(frappe.exceptions.AttachmentLimitReached, file2.insert)
		limit_property.delete()
		frappe.clear_cache(doctype="ToDo")


class TestFile(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.delete_test_data()
		self.upload_file()

	def tearDown(self):
		try:
			frappe.get_doc("File", {"file_name": "file_copy.txt"}).delete()
		except frappe.DoesNotExistError:
			pass

	def delete_test_data(self):
		test_file_data = frappe.get_all(
			"File",
			pluck="name",
			filters={"is_home_folder": 0, "is_attachments_folder": 0},
			order_by="creation desc",
		)
		for f in test_file_data:
			frappe.delete_doc("File", f)

	def upload_file(self):
		_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "file_copy.txt",
				"attached_to_name": "",
				"attached_to_doctype": "",
				"folder": self.get_folder("Test Folder 1", "Home").name,
				"content": "Testing file copy example.",
			}
		)
		_file.save()
		self.saved_folder = _file.folder
		self.saved_name = _file.name
		self.saved_filename = get_files_path(_file.file_name)

	def get_folder(self, folder_name, parent_folder="Home"):
		return frappe.get_doc(
			{"doctype": "File", "file_name": _(folder_name), "is_folder": 1, "folder": _(parent_folder)}
		).insert()

	def tests_after_upload(self):
		self.assertEqual(self.saved_folder, _("Home/Test Folder 1"))
		file_folder = frappe.db.get_value("File", self.saved_name, "folder")
		self.assertEqual(file_folder, _("Home/Test Folder 1"))

	def test_file_copy(self):
		folder = self.get_folder("Test Folder 2", "Home")

		file = frappe.get_doc("File", {"file_name": "file_copy.txt"})
		move_file([{"name": file.name}], folder.name, file.folder)
		file = frappe.get_doc("File", {"file_name": "file_copy.txt"})

		self.assertEqual(_("Home/Test Folder 2"), file.folder)

	def test_folder_depth(self):
		result1 = self.get_folder("d1", "Home")
		self.assertEqual(result1.name, "Home/d1")
		result2 = self.get_folder("d2", "Home/d1")
		self.assertEqual(result2.name, "Home/d1/d2")
		result3 = self.get_folder("d3", "Home/d1/d2")
		self.assertEqual(result3.name, "Home/d1/d2/d3")
		result4 = self.get_folder("d4", "Home/d1/d2/d3")
		_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "folder_copy.txt",
				"attached_to_name": "",
				"attached_to_doctype": "",
				"folder": result4.name,
				"content": "Testing folder copy example",
			}
		)
		_file.save()

	def test_folder_copy(self):
		folder = self.get_folder("Test Folder 2", "Home")
		folder = self.get_folder("Test Folder 3", "Home/Test Folder 2")
		_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "folder_copy.txt",
				"attached_to_name": "",
				"attached_to_doctype": "",
				"folder": folder.name,
				"content": "Testing folder copy example",
			}
		)
		_file.save()

		move_file([{"name": folder.name}], "Home/Test Folder 1", folder.folder)

		file = frappe.get_doc("File", {"file_name": "folder_copy.txt"})
		file_copy_txt = frappe.get_value("File", {"file_name": "file_copy.txt"})
		if file_copy_txt:
			frappe.get_doc("File", file_copy_txt).delete()

		self.assertEqual(_("Home/Test Folder 1/Test Folder 3"), file.folder)

	def test_default_folder(self):
		d = frappe.get_doc({"doctype": "File", "file_name": _("Test_Folder"), "is_folder": 1})
		d.save()
		self.assertEqual(d.folder, "Home")

	def test_on_delete(self):
		file = frappe.get_doc("File", {"file_name": "file_copy.txt"})
		file.delete()

		self.assertEqual(frappe.db.get_value("File", _("Home/Test Folder 1"), "file_size"), 0)

		folder = self.get_folder("Test Folder 3", "Home/Test Folder 1")
		_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "folder_copy.txt",
				"attached_to_name": "",
				"attached_to_doctype": "",
				"folder": folder.name,
				"content": "Testing folder copy example",
			}
		)
		_file.save()

		folder = frappe.get_doc("File", "Home/Test Folder 1/Test Folder 3")
		self.assertRaises(ValidationError, folder.delete)

	def test_same_file_url_update(self):
		attached_to_doctype1, attached_to_docname1 = make_test_doc()
		attached_to_doctype2, attached_to_docname2 = make_test_doc()

		file1 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "file1.txt",
				"attached_to_doctype": attached_to_doctype1,
				"attached_to_name": attached_to_docname1,
				"is_private": 1,
				"content": test_content1,
			}
		).insert()

		file2 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "file2.txt",
				"attached_to_doctype": attached_to_doctype2,
				"attached_to_name": attached_to_docname2,
				"is_private": 1,
				"content": test_content1,
			}
		).insert()

		self.assertEqual(file1.is_private, file2.is_private, 1)
		self.assertEqual(file1.file_url, file2.file_url)
		self.assertTrue(os.path.exists(file1.get_full_path()))

		file1.is_private = 0
		file1.save()

		file2 = frappe.get_doc("File", file2.name)

		self.assertEqual(file1.is_private, file2.is_private, 0)
		self.assertEqual(file1.file_url, file2.file_url)
		self.assertTrue(os.path.exists(file2.get_full_path()))

	def test_parent_directory_validation_in_file_url(self):
		file1 = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "parent_dir.txt",
				"is_private": 1,
				"content": test_content1,
			}
		).insert()

		file1.file_url = "/private/files/../test.txt"
		self.assertRaises(ValidationError, file1.save)

		# No validation to see if file exists
		file1.reload()
		file1.file_url = "/private/files/parent_dir2.txt"
		self.assertRaises(OSError, file1.save)

	def test_file_url_validation(self):
		test_file: "File" = frappe.new_doc("File")
		test_file.update({"file_name": "logo", "file_url": "https://frappe.io/files/frappe.png"})

		self.assertIsNone(test_file.validate())

		# bad path
		test_file.file_url = "/usr/bin/man"
		self.assertRaisesRegex(
			ValidationError, f"Cannot access file path {test_file.file_url}", test_file.validate
		)

		test_file.file_url = None
		test_file.file_name = "/usr/bin/man"
		self.assertRaisesRegex(
			ValidationError, "There is some problem with the file url", test_file.validate
		)

		test_file.file_url = None
		test_file.file_name = "_file"
		self.assertRaisesRegex(IOError, "does not exist", test_file.validate)

		test_file.file_url = None
		test_file.file_name = "/private/files/_file"
		self.assertRaisesRegex(ValidationError, "File name cannot have", test_file.validate)

	def test_make_thumbnail(self):
		# test web image
		test_file: "File" = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "logo",
				"file_url": frappe.utils.get_url("/_test/assets/image.jpg"),
			}
		).insert(ignore_permissions=True)

		test_file.make_thumbnail()
		self.assertEqual(test_file.thumbnail_url, "/files/image_small.jpg")

		# test web image without extension
		test_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "logo",
				"file_url": frappe.utils.get_url("/_test/assets/image"),
			}
		).insert(ignore_permissions=True)

		test_file.make_thumbnail()
		self.assertTrue(test_file.thumbnail_url.endswith("_small.jpeg"))

		# test local image
		test_file.db_set("thumbnail_url", None)
		test_file.reload()
		test_file.file_url = "/files/image_small.jpg"
		test_file.make_thumbnail(suffix="xs", crop=True)
		self.assertEqual(test_file.thumbnail_url, "/files/image_small_xs.jpg")

		frappe.clear_messages()
		test_file.db_set("thumbnail_url", None)
		test_file.reload()
		test_file.file_url = frappe.utils.get_url("unknown.jpg")
		test_file.make_thumbnail(suffix="xs")
		self.assertEqual(
			json.loads(frappe.message_log[0]).get("message"),
			f"File '{frappe.utils.get_url('unknown.jpg')}' not found",
		)
		self.assertEqual(test_file.thumbnail_url, None)

	def test_file_unzip(self):
		file_path = frappe.get_app_path("frappe", "www/_test/assets/file.zip")
		public_file_path = frappe.get_site_path("public", "files")
		try:
			import shutil

			shutil.copy(file_path, public_file_path)
		except Exception:
			pass

		test_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_url": "/files/file.zip",
			}
		).insert(ignore_permissions=True)

		self.assertListEqual(
			[file.file_name for file in unzip_file(test_file.name)],
			["css_asset.css", "image.jpg", "js_asset.min.js"],
		)

		test_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_url": frappe.utils.get_url("/_test/assets/image.jpg"),
			}
		).insert(ignore_permissions=True)
		self.assertRaisesRegex(ValidationError, "not a zip file", test_file.unzip)

	def test_create_file_without_file_url(self):
		test_file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "logo",
				"content": "frappe",
			}
		).insert()
		assert test_file is not None

	def test_symlinked_files_folder(self):
		files_dir = os.path.abspath(get_files_path())
		with convert_to_symlink(files_dir):
			file = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": "symlinked_folder_test.txt",
					"content": "42",
				}
			)
			file.save()
			file.content = ""
			file._content = ""
			file.save().reload()
			self.assertIn("42", file.get_content())


@contextmanager
def convert_to_symlink(directory):
	"""Moves a directory to temp directory and symlinks original path for testing"""
	try:
		new_directory = shutil.move(directory, tempfile.mkdtemp())
		os.symlink(new_directory, directory)
		yield
	finally:
		os.unlink(directory)
		shutil.move(new_directory, directory)


class TestAttachment(FrappeTestCase):
	test_doctype = "Test For Attachment"

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.get_doc(
			doctype="DocType",
			name=cls.test_doctype,
			module="Custom",
			custom=1,
			fields=[
				{"label": "Title", "fieldname": "title", "fieldtype": "Data"},
				{"label": "Attachment", "fieldname": "attachment", "fieldtype": "Attach"},
			],
		).insert(ignore_if_duplicate=True)

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()
		frappe.delete_doc("DocType", cls.test_doctype)

	def test_file_attachment_on_update(self):
		doc = frappe.get_doc(doctype=self.test_doctype, title="test for attachment on update").insert()

		file = frappe.get_doc(
			{"doctype": "File", "file_name": "test_attach.txt", "content": "Test Content"}
		).save()

		doc.attachment = file.file_url
		doc.save()

		exists = frappe.db.exists(
			"File",
			{
				"file_name": "test_attach.txt",
				"file_url": file.file_url,
				"attached_to_doctype": self.test_doctype,
				"attached_to_name": doc.name,
				"attached_to_field": "attachment",
			},
		)

		self.assertTrue(exists)


class TestAttachmentsAccess(FrappeTestCase):
	def setUp(self) -> None:
		frappe.db.delete("File", {"is_folder": 0})

	def test_list_private_attachments(self):
		frappe.set_user("test4@example.com")
		self.attached_to_doctype, self.attached_to_docname = make_test_doc()

		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test_user_attachment.txt",
				"attached_to_doctype": self.attached_to_doctype,
				"attached_to_name": self.attached_to_docname,
				"content": "Testing User",
				"is_private": 1,
			}
		).insert()

		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test_user_standalone.txt",
				"content": "User Home",
				"is_private": 1,
			}
		).insert()

		frappe.set_user("test@example.com")

		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test_sm_attachment.txt",
				"attached_to_doctype": self.attached_to_doctype,
				"attached_to_name": self.attached_to_docname,
				"content": "Testing System Manager",
				"is_private": 1,
			}
		).insert()

		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test_sm_standalone.txt",
				"content": "System Manager Home",
				"is_private": 1,
			}
		).insert()

		system_manager_files = [file.file_name for file in get_files_in_folder("Home")["files"]]
		system_manager_attachments_files = [
			file.file_name for file in get_files_in_folder("Home/Attachments")["files"]
		]

		frappe.set_user("test4@example.com")
		user_files = [file.file_name for file in get_files_in_folder("Home")["files"]]
		user_attachments_files = [
			file.file_name for file in get_files_in_folder("Home/Attachments")["files"]
		]

		self.assertIn("test_sm_standalone.txt", system_manager_files)
		self.assertNotIn("test_sm_standalone.txt", user_files)

		self.assertIn("test_user_standalone.txt", user_files)
		self.assertNotIn("test_user_standalone.txt", system_manager_files)

		self.assertIn("test_sm_attachment.txt", system_manager_attachments_files)
		self.assertIn("test_user_attachment.txt", system_manager_attachments_files)
		self.assertIn("test_user_attachment.txt", user_attachments_files)

	def tearDown(self) -> None:
		frappe.set_user("Administrator")
		frappe.db.rollback()


class TestPrivateFileAccess(FrappeTestCase):
	"""Knowing the URL of a private file must not be enough to get access to it."""

	def setUp(self):
		self.owner_user = self.make_user()
		self.other_user = self.make_user()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def make_user(self):
		email = f"{frappe.generate_hash(length=10)}@example.com"
		frappe.get_doc(
			doctype="User", email=email, first_name="File", user_type="Website User", send_welcome_email=0
		).insert(ignore_permissions=True)
		return email

	def make_private_file(self):
		frappe.set_user(self.owner_user)
		return frappe.get_doc(
			doctype="File",
			file_name=f"{frappe.generate_hash(length=10)}.txt",
			content=frappe.generate_hash(),
			is_private=1,
		).insert()

	def test_insert_with_url_of_private_file(self):
		private_file = self.make_private_file()

		# the owner may reuse it
		frappe.get_doc(doctype="File", file_url=private_file.file_url).insert()

		for user in (self.other_user, "Guest"):
			frappe.set_user(user)
			file = frappe.get_doc(doctype="File", file_url=private_file.file_url)
			self.assertRaises(frappe.PermissionError, file.insert, ignore_permissions=True)

	def test_file_url_change_permission(self):
		private_file = self.make_private_file()

		frappe.set_user(self.other_user)
		other = frappe.get_doc(
			doctype="File", file_url="https://example.com/x.pdf", file_name="x.pdf", is_private=1
		)
		# skip the request that checks whether the remote file exists
		with patch.object(type(other), "validate_remote_file"):
			other.insert()

		other.file_url = private_file.file_url
		self.assertRaises(frappe.PermissionError, other.save)

	def test_dot_segment_cannot_bypass_private_file_access(self):
		private_file = self.make_private_file()
		name = private_file.file_url.rsplit("/", 1)[1]

		own_file = self.make_own_file()

		for file_url in (f"/private/files/./{name}", f"/private/files/{name.replace('.', '%2E')}"):
			file = frappe.get_doc(doctype="File", file_url=file_url)
			self.assertRaises(frappe.PermissionError, file.insert)

			own_file.reload()
			own_file.file_url = file_url
			self.assertRaises(frappe.PermissionError, own_file.save)

	def test_file_url_is_normalised(self):
		for messy in ("/private/files/./a.txt", "/private/files/.//a.txt"):
			file = frappe.new_doc("File")
			file.file_url = messy
			file.normalize_file_url()
			self.assertEqual(file.file_url, "/private/files/a.txt")

		for file_url in ("/private/files/foo/../a.txt", "/files/../../private/files/a.txt"):
			file = frappe.new_doc("File")
			file.file_url = file_url
			self.assertRaisesRegex(frappe.ValidationError, "File URL", file.normalize_file_url)

	def make_own_file(self):
		frappe.set_user(self.other_user)
		file = frappe.get_doc(
			doctype="File", file_name="own.txt", content=frappe.generate_hash(), is_private=1
		).insert()
		# tests change the file_url, the inserted doc needs its own to clean up on rollback
		return frappe.get_doc("File", file.name)

	def test_absolute_url_of_private_file(self):
		private_file = self.make_private_file()
		own_file = self.make_own_file()

		for host in (get_url(), "https://alias.example.com"):
			file = frappe.get_doc(doctype="File", file_url=host + private_file.file_url)
			self.assertRaises(frappe.PermissionError, file.insert)

			own_file.reload()
			own_file.file_url = host + private_file.file_url
			self.assertRaises(frappe.PermissionError, own_file.save)

		# for a user with access, a link to this site becomes a local file
		frappe.set_user(self.owner_user)
		file = frappe.get_doc(doctype="File", file_url=get_url() + private_file.file_url).insert()
		self.assertEqual((file.file_url, file.is_private), (private_file.file_url, 1))

	def test_site_url_and_update_cannot_bypass_private_file_access(self):
		private_file = self.make_private_file()
		name = private_file.file_url.rsplit("/", 1)[1]
		own_file = self.make_own_file()

		for file_url in (
			f"{get_url()}/private/files/{name}",
			f"{get_url()}/private/files/./{name}",
			f"/private/files/./{name}",
			f"/private/files/%2e/{name}",
		):
			file = frappe.get_doc(doctype="File", file_url=file_url, file_name=name, is_private=1)
			self.assertRaises(frappe.PermissionError, file.insert)

			own_file.reload()
			own_file.file_url = file_url
			self.assertRaises(frappe.PermissionError, own_file.save)

	def test_site_url_is_normalised(self):
		file = frappe.new_doc("File")
		file.file_url = f"{get_url()}/private/files/.//a.txt"
		file.normalize_file_url()
		self.assertEqual(file.file_url, f"{get_url()}/private/files/a.txt")

	def test_name_of_private_file_without_file_url(self):
		private_file = self.make_private_file()
		own_file = self.make_own_file()
		file_name = private_file.file_url.rsplit("/", 1)[1]

		for is_private in (0, 1):
			file = frappe.get_doc(doctype="File", file_name=file_name, is_private=is_private)
			self.assertRaises(frappe.PermissionError, file.insert)

		own_file.file_url = ""
		own_file.file_name = file_name
		self.assertRaises(frappe.PermissionError, own_file.save)

		# uploading a file with the same name is fine, it is stored under another name
		file = frappe.get_doc(doctype="File", file_name=file_name, content="other", is_private=1).insert()
		self.assertNotEqual(file.file_url, private_file.file_url)

	def test_privacy_change_only_moves_the_file_at_file_url(self):
		private_file = self.make_private_file()
		name = private_file.file_url.rsplit("/", 1)[1]
		own_file = self.make_own_file()

		for file_url in (f"/private/files/folder/{name}", f"/files/folder/{name}"):
			own_file.reload()
			own_file.file_url = file_url
			own_file.is_private = 0
			self.assertRaises(OSError, own_file.save)
			self.assertTrue(os.path.exists(private_file.get_full_path()))
			self.assertEqual(frappe.db.get_value("File", private_file.name, "is_private"), 1)

	def get_attachments(self, user):
		return frappe.get_all(
			"File",
			filters={"attached_to_doctype": "User", "attached_to_name": user},
			fields=["file_url", "is_private"],
		)

	def test_attach_field_with_private_file_of_another_user(self):
		private_file = self.make_private_file()

		frappe.set_user(self.other_user)
		user = frappe.get_doc("User", self.other_user)
		user.user_image = private_file.file_url
		user.save(ignore_permissions=True)

		self.assertEqual(self.get_attachments(self.other_user), [])
		self.assertFalse(has_permission(frappe.get_doc("File", private_file.name), "read"))

	def test_failed_attach_shows_no_message_on_save(self):
		private_file = self.make_private_file()

		frappe.set_user(self.other_user)
		user = frappe.get_doc("User", self.other_user)
		user.user_image = private_file.file_url
		frappe.clear_messages()
		user.save(ignore_permissions=True)

		self.assertEqual(self.get_attachments(self.other_user), [])
		self.assertFalse(frappe.message_log)

	def test_attach_field_with_own_private_file(self):
		private_file = self.make_private_file()

		user = frappe.get_doc("User", self.owner_user)
		user.user_image = private_file.file_url
		user.save(ignore_permissions=True)

		attached = {"file_url": private_file.file_url, "is_private": 1}
		self.assertEqual(self.get_attachments(self.owner_user), [attached])

		# a file that is attached elsewhere gets a second record, which stays private
		todo = frappe.get_doc(doctype="ToDo", description="test").insert(ignore_permissions=True)
		frappe.db.set_value(
			"File", private_file.name, {"attached_to_doctype": "ToDo", "attached_to_name": todo.name}
		)
		user.user_image = None
		user.save(ignore_permissions=True)
		user.user_image = private_file.file_url
		user.save(ignore_permissions=True)
		self.assertEqual(self.get_attachments(self.owner_user), [attached])

	def test_unchanged_attach_field_is_not_reattached(self):
		private_file = self.make_private_file()
		frappe.db.set_value("User", self.other_user, "user_image", private_file.file_url)

		frappe.set_user(self.other_user)
		with patch.object(frappe.get_doc("User", self.other_user).__class__, "log_error") as log_error:
			frappe.get_doc("User", self.other_user).save(ignore_permissions=True)
		log_error.assert_not_called()

	def test_folder_cannot_have_file_url(self):
		folder = frappe.get_doc(
			doctype="File", file_name=frappe.generate_hash(length=10), is_folder=1, folder="Home"
		)
		folder.insert()
		self.assertFalse(folder.file_url)

		folder.file_url = "/private/files/somewhere.txt"
		self.assertRaises(frappe.ValidationError, folder.save)

		folder = frappe.get_doc(
			doctype="File", file_name="folder", is_folder=1, folder="Home", file_url="/private/files/a.txt"
		)
		self.assertRaises(frappe.ValidationError, folder.insert)


class TestSaveFile(FrappeTestCase):
	"""`frappe.utils.file_manager.save_file`"""

	def setUp(self):
		self.file_name = f"{frappe.generate_hash(length=10)}.txt"
		self.content = frappe.generate_hash().encode()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def get_files_on_disk(self):
		stem = self.file_name.split(".")[0]
		return [
			(is_private, file_name)
			for is_private in (0, 1)
			for file_name in os.listdir(get_files_path(is_private=is_private))
			if file_name.startswith(stem)
		]

	def test_content_is_written_once(self):
		for is_private in (0, 1):
			file = save_file(self.file_name, self.content, None, None, is_private=is_private)
			prefix = "/private/files/" if is_private else "/files/"
			self.assertEqual(file.file_url, prefix + self.file_name)
			self.assertEqual((file.file_name, file.is_private), (self.file_name, is_private))
			self.assertEqual(frappe.get_doc("File", file.name).get_content(), self.content.decode())
			self.assertEqual(self.get_files_on_disk(), [(is_private, self.file_name)])

			file.delete()
			self.assertEqual(self.get_files_on_disk(), [])

	def test_nothing_is_left_on_disk_after_rollback(self):
		save_file(self.file_name, self.content, None, None)
		frappe.db.rollback()
		self.assertEqual(self.get_files_on_disk(), [])

	def test_name_in_use_gets_a_suffix(self):
		first = save_file(self.file_name, self.content, None, None, is_private=1)
		second = save_file(self.file_name, b"other " + self.content, None, None, is_private=1)
		self.assertNotEqual(first.file_url, second.file_url)
		self.assertEqual(first.get_content(), self.content)
		self.assertEqual(len(self.get_files_on_disk()), 2)

	def test_empty_content(self):
		file_urls = set()
		for _i in range(2):
			file = save_file(self.file_name, b"", None, None, is_private=1)
			self.assertTrue(file.file_url.startswith("/private/files/"))
			self.assertEqual(os.path.getsize(file.get_full_path()), 0)
			file_urls.add(file.file_url)

		# each empty file written to disk is the one its File points at
		self.assertEqual(len(file_urls), 2)
		self.assertEqual(
			sorted(file_urls), sorted(f"/private/files/{name}" for _p, name in self.get_files_on_disk())
		)

	def test_decode_and_attached_fields(self):
		todo = frappe.get_doc(doctype="ToDo", description="test").insert()
		encoded = "data:text/plain;base64," + base64.b64encode(self.content).decode()
		file = save_file(
			self.file_name, encoded, "ToDo", todo.name, folder="Home", decode=True, df="description"
		)
		file = frappe.get_doc("File", file.name)
		self.assertEqual(file.get_content(), self.content.decode())
		self.assertEqual(file.file_size, len(self.content))
		self.assertEqual(
			(file.attached_to_doctype, file.attached_to_name, file.attached_to_field, file.folder),
			("ToDo", todo.name, "description", "Home"),
		)

	def test_same_content_as_private_file_of_another_user(self):
		private_file = save_file(self.file_name, self.content, None, None, is_private=1)

		user = frappe.get_doc(
			doctype="User",
			email=f"{frappe.generate_hash(length=10)}@example.com",
			first_name="File",
			send_welcome_email=0,
		).insert()
		frappe.set_user(user.name)
		self.assertFalse(has_permission(private_file, "read"))

		file = save_file("copy.txt", self.content, None, None, is_private=1)
		self.assertEqual(file.owner, user.name)
		self.assertEqual(file.file_url, private_file.file_url)
		self.assertEqual(len(self.get_files_on_disk()), 1)


class TestFilePermission(FrappeTestCase):
	def setUp(self):
		self.website_user = self.make_user("Website User")
		self.desk_user = self.make_user("System User")
		self.todo = frappe.get_doc(doctype="ToDo", description="test").insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def make_user(self, user_type):
		user = frappe.get_doc(
			doctype="User",
			email=f"{frappe.generate_hash(length=10)}@example.com",
			first_name="File",
			send_welcome_email=0,
		).insert()
		if user_type == "System User":
			user.add_roles("Blogger")
		self.assertEqual(user.user_type, user_type)
		return user.name

	def make_file(self, **kwargs):
		return frappe.get_doc(
			doctype="File",
			file_name=f"{frappe.generate_hash(length=10)}.txt",
			content=frappe.generate_hash(),
			**kwargs,
		).insert()

	def assertPermissions(self, file, user, read, write):
		frappe.set_user(user)
		self.addCleanup(frappe.set_user, "Administrator")
		for ptype, expected in (("read", read), ("write", write), ("delete", write)):
			self.assertEqual(bool(has_permission(file, ptype, user)), expected, (user, ptype))
		frappe.set_user("Administrator")

	def test_public_file_is_read_only_for_other_users(self):
		unattached = self.make_file()
		attached = self.make_file(attached_to_doctype="ToDo", attached_to_name=self.todo.name)

		for user in (self.website_user, self.desk_user, "Guest"):
			self.assertPermissions(unattached, user, read=True, write=False)
			self.assertPermissions(attached, user, read=True, write=False)

	def test_attachment_change_checks_stored_record(self):
		file = self.make_file(is_private=1, attached_to_doctype="ToDo", attached_to_name=self.todo.name)
		target = frappe.get_doc(doctype="ToDo", description="test").insert()
		frappe.share.add("ToDo", target.name, self.desk_user, write=1)

		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(self.desk_user)
		self.assertTrue(target.has_permission("write"))

		file = frappe.get_doc("File", file.name)
		file.attached_to_name = target.name
		self.assertRaises(frappe.PermissionError, file.save)

		# a user may still attach their own file to a document
		own_file = self.make_file(is_private=1)
		own_file.update({"attached_to_doctype": "ToDo", "attached_to_name": target.name})
		own_file.save()
		self.assertEqual(frappe.db.get_value("File", own_file.name, "attached_to_name"), target.name)

	def test_move_file_between_folders_of_another_user(self):
		folder = frappe.get_doc(
			doctype="File", file_name=frappe.generate_hash(length=10), is_folder=1, folder="Home"
		).insert()
		other_file = self.make_file(folder="Home")

		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(self.desk_user)
		own_file = self.make_file(folder="Home")
		move_file([{"name": own_file.name}], folder.name, "Home")
		self.assertEqual(frappe.db.get_value("File", own_file.name, "folder"), folder.name)

		self.assertRaises(
			frappe.PermissionError, move_file, [{"name": other_file.name}], folder.name, "Home"
		)

	def test_move_file_only_saves_folders(self):
		private_file = self.make_file(is_private=1)
		modified = frappe.db.get_value("File", private_file.name, "modified")

		self.addCleanup(frappe.set_user, "Administrator")
		for user in (self.website_user, self.desk_user):
			frappe.set_user(user)
			for old_parent, new_parent in ((private_file.name, "Home"), ("Home", private_file.name)):
				self.assertRaises(
					frappe.ValidationError, move_file, "[]", new_parent=new_parent, old_parent=old_parent
				)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("File", private_file.name, "modified"), modified)

	def test_move_folder_with_file_of_another_user(self):
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(self.desk_user)
		folder = create_new_folder(frappe.generate_hash(length=10), "Home")
		target = create_new_folder(frappe.generate_hash(length=10), "Home")

		frappe.set_user("Administrator")
		other_file = self.make_file(folder=folder.name)

		# renaming the folder moves its contents, the user may not change them directly
		frappe.set_user(self.desk_user)
		self.assertFalse(has_permission(other_file, "write"))
		move_file([{"name": folder.name}], target.name, "Home")
		new_folder = f"{target.name}/{folder.file_name}"
		self.assertTrue(frappe.db.exists("File", new_folder))
		self.assertEqual(frappe.db.get_value("File", other_file.name, "folder"), new_folder)

	def test_query_conditions_combine_with_other_hooks(self):
		conditions = get_permission_query_conditions(self.desk_user)
		public_file = self.make_file()
		files = frappe.db.sql(
			f"select name from `tabFile` where name = %s and {conditions} and 1 = 0", public_file.name
		)
		self.assertFalse(files)


class TestFilePathBounds(FrappeTestCase):
	"""A file path must stay inside the files folder, not a folder whose name starts with it."""

	def setUp(self):
		files_path = os.path.realpath(get_files_path(is_private=1))
		self.sibling = f"{files_path}_{frappe.generate_hash(length=10)}"
		os.mkdir(self.sibling)
		with open(os.path.join(self.sibling, "secret.txt"), "w") as f:
			f.write("secret")
		self.link_name = frappe.generate_hash(length=10)
		os.symlink(self.sibling, os.path.join(files_path, self.link_name))

	def tearDown(self):
		os.unlink(get_files_path(self.link_name, is_private=1))
		shutil.rmtree(self.sibling)
		frappe.db.rollback()

	def test_file_url_in_sibling_folder(self):
		file = frappe.get_doc(
			doctype="File", file_name=f"{self.link_name}.txt", content="test", is_private=1
		).insert()
		file.file_url = f"/private/files/{self.link_name}/secret.txt"
		self.assertRaisesRegex(ValidationError, "The File URL you've entered is incorrect", file.save)

	def test_get_file_path_in_sibling_folder(self):
		from frappe.utils.file_manager import get_file_path

		self.assertRaisesRegex(
			ValidationError,
			"Cannot access file path",
			get_file_path,
			f"/private/files/{self.link_name}/secret.txt",
		)


class TestFileUtils(FrappeTestCase):
	def test_extract_images_from_doc(self):
		# with filename in data URI
		todo = frappe.get_doc(
			{
				"doctype": "ToDo",
				"description": 'Test <img src="data:image/png;filename=pix.png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=">',
			}
		).insert()
		self.assertTrue(frappe.db.exists("File", {"attached_to_name": todo.name}))
		self.assertIn('<img src="/files/pix.png">', todo.description)
		self.assertListEqual(get_attached_images("ToDo", [todo.name])[todo.name], ["/files/pix.png"])

		# without filename in data URI
		todo = frappe.get_doc(
			{
				"doctype": "ToDo",
				"description": 'Test <img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=">',
			}
		).insert()
		filename = frappe.db.exists("File", {"attached_to_name": todo.name})
		self.assertIn(f'<img src="{frappe.get_doc("File", filename).file_url}', todo.description)

	def test_create_new_folder(self):
		folder = create_new_folder("test_folder", "Home")
		self.assertTrue(folder.is_folder)


class TestFileOptimization(FrappeTestCase):
	def test_optimize_file(self):
		with make_test_image_file() as test_file:
			original_size = test_file.file_size
			original_content_hash = test_file.content_hash

			test_file.optimize_file()
			optimized_size = test_file.file_size
			updated_content_hash = test_file.content_hash

			self.assertLess(optimized_size, original_size)
			self.assertNotEqual(original_content_hash, updated_content_hash)

	def test_optimize_svg(self):
		file_path = frappe.get_app_path("frappe", "tests/data/sample_svg.svg")
		with open(file_path, "rb") as f:
			file_content = f.read()
		test_file = frappe.get_doc(
			{"doctype": "File", "file_name": "sample_svg.svg", "content": file_content}
		).insert()
		self.assertRaises(TypeError, test_file.optimize_file)
		test_file.delete()

	def test_optimize_textfile(self):
		test_file = frappe.get_doc(
			{"doctype": "File", "file_name": "sample_text.txt", "content": "Text files cannot be optimized"}
		).insert()
		self.assertRaises(NotImplementedError, test_file.optimize_file)
		test_file.delete()

	def test_optimize_folder(self):
		test_folder = frappe.get_doc("File", "Home/Attachments")
		self.assertRaises(TypeError, test_folder.optimize_file)

	def test_revert_optimized_file_on_rollback(self):
		with make_test_image_file() as test_file:
			image_path = test_file.get_full_path()
			size_before_optimization = os.stat(image_path).st_size
			test_file.optimize_file()
			frappe.db.rollback()
			size_after_rollback = os.stat(image_path).st_size

			self.assertEqual(size_before_optimization, size_after_rollback)


class TestGuestFileAndAttachments(FrappeTestCase):
	def setUp(self) -> None:
		frappe.db.delete("File", {"is_folder": 0})
		frappe.get_doc(
			doctype="DocType",
			name="Test For Attachment",
			module="Custom",
			custom=1,
			fields=[
				{"label": "Title", "fieldname": "title", "fieldtype": "Data"},
				{"label": "Attachment", "fieldname": "attachment", "fieldtype": "Attach"},
			],
		).insert(ignore_if_duplicate=True)

	def tearDown(self) -> None:
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.delete_doc("DocType", "Test For Attachment")

	def test_attach_unattached_guest_file(self):
		"""Ensure that unattached files are attached on doc update."""
		f = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test_private_guest_attachment.txt",
				"content": "Guest Home",
				"is_private": 1,
			}
		).insert(ignore_permissions=True)

		d = frappe.get_doc(
			{
				"doctype": "Test For Attachment",
				"title": "Test for attachment on update",
				"attachment": f.file_url,
				"assigned_by": frappe.session.user,
			}
		)
		d.save()

		self.assertTrue(
			frappe.db.exists(
				"File",
				{
					"file_name": "test_private_guest_attachment.txt",
					"file_url": f.file_url,
					"attached_to_doctype": "Test For Attachment",
					"attached_to_name": d.name,
					"attached_to_field": "attachment",
				},
			)
		)

	def test_list_private_guest_single_file(self):
		"""Ensure that guests are not able to read private standalone guest files."""
		frappe.set_user("Guest")

		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test_private_guest_single_txt",
				"content": "Private single File",
				"is_private": 1,
			}
		).insert(ignore_permissions=True)

		self.assertFalse(file.is_downloadable())

	def test_list_private_guest_attachment(self):
		"""Ensure that guests are not able to read private guest attachments."""
		frappe.set_user("Guest")

		self.attached_to_doctype, self.attached_to_docname = make_test_doc(ignore_permissions=True)

		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "test_private_guest_attachment.txt",
				"attached_to_doctype": self.attached_to_doctype,
				"attached_to_name": self.attached_to_docname,
				"content": "Private Attachment",
				"is_private": 1,
			}
		).insert(ignore_permissions=True)

		self.assertFalse(file.is_downloadable())

	def test_private_remains_private_even_if_same_hash(self):
		file_name = "test" + frappe.generate_hash()
		content = file_name.encode()

		doc_pub: "File" = frappe.new_doc("File")  # type: ignore
		doc_pub.file_url = f"/files/{file_name}.txt"
		doc_pub.content = content
		doc_pub.save()

		doc_pri: "File" = frappe.new_doc("File")  # type: ignore
		doc_pri.file_url = f"/private/files/{file_name}.txt"
		doc_pri.is_private = False
		doc_pri.content = content
		doc_pri.save()

		doc_pub.reload()
		doc_pri.reload()

		self.assertEqual(doc_pub.is_private, 0)
		self.assertEqual(doc_pri.is_private, 1)

		self.assertEqual(doc_pub.file_url, f"/files/{file_name}.txt")
		self.assertEqual(doc_pri.file_url, f"/private/files/{file_name}.txt")

		self.assertEqual(doc_pub.get_content(), content)
		self.assertEqual(doc_pri.get_content(), content)

		# Deleting a public File should not delete the private File's disk file
		doc_pub.delete()
		self.assertTrue(os.path.exists(doc_pri.get_full_path()))

		# TODO: Migrate existing Files that have a mismatch between `is_private` and `file_url` prefix?
		# self.assertFalse(os.path.exists(doc_pub.get_full_path()))

		self.assertEqual(doc_pri.get_content(), content)
		doc_pri.delete()
		self.assertFalse(os.path.exists(doc_pri.get_full_path()))
