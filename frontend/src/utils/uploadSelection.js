// Each transfer handles its own file error so the other selections keep uploading.
export async function uploadSelection(files, transfer) {
  let next = 0;
  async function uploadNext() {
    while (next < files.length) {
      const position = next++;
      await transfer(files[position], position);
    }
  }
  await Promise.all(Array.from({ length: Math.min(3, files.length) }, uploadNext));
}
